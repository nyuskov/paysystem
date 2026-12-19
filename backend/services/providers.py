"""Абстракция платёжного провайдера (эквайринга).

Боевой провайдер подключается реализацией PaymentProvider и регистрацией
в _PROVIDERS. Пока реализован FakeProvider для локальной разработки.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from core.config import settings
from core.security import verify_hmac_sha256
from models.payment import Payment, Refund


class ProviderError(Exception):
    pass


class ProviderSignatureError(ProviderError):
    pass


@dataclass(slots=True)
class ProviderPaymentResult:
    provider_payment_id: str
    checkout_url: str
    status: str = "requires_action"


@dataclass(slots=True)
class ProviderRefundResult:
    provider_refund_id: str
    status: str = "succeeded"


@dataclass(slots=True)
class ProviderEvent:
    provider_event_id: str
    event_type: str
    provider_payment_id: str | None = None
    provider_refund_id: str | None = None
    payload: dict[str, Any] | None = None


class PaymentProvider(Protocol):
    name: str

    async def create_payment(self, payment: Payment) -> ProviderPaymentResult: ...

    async def capture_payment(self, payment: Payment) -> None: ...

    async def cancel_payment(self, payment: Payment) -> None: ...

    async def create_refund(
        self, payment: Payment, refund: Refund
    ) -> ProviderRefundResult: ...

    def parse_callback(
        self, raw_body: bytes, headers: Mapping[str, str]
    ) -> ProviderEvent: ...


class FakeProvider:
    """Эмуляция эквайринга для dev: оплата завершается через /checkout/.../simulate."""

    name = "fake"

    async def create_payment(self, payment: Payment) -> ProviderPaymentResult:
        return ProviderPaymentResult(
            provider_payment_id=f"fake_pay_{payment.id}",
            checkout_url=f"{settings.app_base_url}/pay/{payment.id}",
            status="requires_action",
        )

    async def capture_payment(self, payment: Payment) -> None:
        return None

    async def cancel_payment(self, payment: Payment) -> None:
        return None

    async def create_refund(
        self, payment: Payment, refund: Refund
    ) -> ProviderRefundResult:
        return ProviderRefundResult(
            provider_refund_id=f"fake_refund_{refund.id}",
            status="succeeded",
        )

    def parse_callback(
        self, raw_body: bytes, headers: Mapping[str, str]
    ) -> ProviderEvent:
        signature = headers.get("x-provider-signature", "")
        secret = settings.provider_webhook_secret.get_secret_value()
        if not signature or not verify_hmac_sha256(secret, raw_body, signature):
            raise ProviderSignatureError("Invalid provider signature")
        data = json.loads(raw_body)
        return ProviderEvent(
            provider_event_id=str(data["event_id"]),
            event_type=str(data["type"]),
            provider_payment_id=data.get("provider_payment_id"),
            provider_refund_id=data.get("provider_refund_id"),
            payload=data,
        )


_PROVIDERS: dict[str, PaymentProvider] = {
    FakeProvider.name: FakeProvider(),
}


def get_provider(name: str | None = None) -> PaymentProvider:
    provider_name = name or settings.provider
    provider = _PROVIDERS.get(provider_name)
    if provider is None:
        raise ProviderError(f"Unknown payment provider: {provider_name}")
    return provider
