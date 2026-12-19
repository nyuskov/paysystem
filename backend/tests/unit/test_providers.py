import json
import uuid

import pytest

from core.config import settings
from core.security import hmac_sha256_hex
from models.payment import Payment, Refund
from services.providers import (
    FakeProvider,
    ProviderError,
    ProviderSignatureError,
    get_provider,
)


def _signed_header(body: bytes) -> str:
    secret = settings.provider_webhook_secret.get_secret_value()
    return "sha256=" + hmac_sha256_hex(secret, body)


def test_get_provider_fake_and_unknown():
    provider = get_provider("fake")
    assert isinstance(provider, FakeProvider)
    assert get_provider().name == "fake"

    with pytest.raises(ProviderError):
        get_provider("unknown-provider")


async def test_fake_provider_create_payment():
    provider = FakeProvider()
    payment = Payment(
        id=uuid.uuid4(),
        amount_minor=1000,
        currency="RUB",
        order_id="order-1",
        idempotency_key="order-1",
    )

    result = await provider.create_payment(payment)

    assert result.provider_payment_id == f"fake_pay_{payment.id}"
    assert result.checkout_url == f"{settings.app_base_url}/pay/{payment.id}"
    assert result.status == "requires_action"


async def test_fake_provider_create_refund_and_noops():
    provider = FakeProvider()
    payment = Payment(
        id=uuid.uuid4(),
        amount_minor=1000,
        currency="RUB",
        order_id="o",
        idempotency_key="o",
    )
    refund = Refund(id=uuid.uuid4(), payment_id=payment.id, amount_minor=500)

    result = await provider.create_refund(payment, refund)
    assert result.provider_refund_id == f"fake_refund_{refund.id}"
    assert result.status == "succeeded"

    assert await provider.capture_payment(payment) is None
    assert await provider.cancel_payment(payment) is None


def test_fake_provider_parse_callback_valid():
    provider = FakeProvider()
    body = json.dumps(
        {
            "event_id": "evt-1",
            "type": "payment.succeeded",
            "provider_payment_id": "fake_pay_123",
        }
    ).encode()

    event = provider.parse_callback(
        body, {"x-provider-signature": _signed_header(body)}
    )

    assert event.provider_event_id == "evt-1"
    assert event.event_type == "payment.succeeded"
    assert event.provider_payment_id == "fake_pay_123"
    assert event.payload is not None


def test_fake_provider_parse_callback_invalid_signature():
    provider = FakeProvider()
    body = b'{"event_id":"evt-2","type":"payment.failed"}'

    with pytest.raises(ProviderSignatureError):
        provider.parse_callback(body, {"x-provider-signature": "bad"})

    with pytest.raises(ProviderSignatureError):
        provider.parse_callback(body, {})
