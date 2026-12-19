import json
import uuid

from sqlalchemy import select

from core.config import settings
from core.security import hmac_sha256_hex
from models.payment import (
    Refund,
    RefundStatus,
    WebhookDelivery,
    WebhookDeliveryStatus,
    WebhookEndpoint,
    utcnow,
)
from services import payments as payments_service
from services.providers import ProviderRefundResult
from tests.integration.helpers import (
    create_payment,
    pay_successfully,
    register_and_login,
    setup_store_and_key,
)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signed(body: bytes) -> dict[str, str]:
    secret = settings.provider_webhook_secret.get_secret_value()
    return {
        "X-Provider-Signature": "sha256=" + hmac_sha256_hex(secret, body),
        "Content-Type": "application/json",
    }


async def test_home_and_checkout_error_paths(client, monkeypatch):
    home = await client.get("/v1/home/")
    assert home.status_code == 200

    unknown_id = uuid.uuid4()
    checkout_missing = await client.get(f"/v1/checkout/{unknown_id}")
    assert checkout_missing.status_code == 404

    simulate_missing = await client.post(
        f"/v1/checkout/{unknown_id}/simulate", json={"success": True}
    )
    assert simulate_missing.status_code == 404

    # В production (DEBUG=false) эмуляция недоступна
    monkeypatch.setattr(settings, "debug", False)
    disabled = await client.post(
        f"/v1/checkout/{unknown_id}/simulate", json={"success": True}
    )
    assert disabled.status_code == 404
    assert disabled.json()["detail"] == "Not available"
    monkeypatch.setattr(settings, "debug", True)


async def test_dashboard_filters_and_not_found(client):
    token = await register_and_login(client)
    store_id, api_key = await setup_store_and_key(client, token)

    paid = await create_payment(client, api_key, order_id="f-paid")
    await pay_successfully(client, paid["id"])
    await create_payment(client, api_key, order_id="f-pending")

    only_succeeded = await client.get(
        "/v1/billing/transactions?status=succeeded", headers=_auth(token)
    )
    assert only_succeeded.status_code == 200
    assert [p["order_id"] for p in only_succeeded.json()] == ["f-paid"]

    by_store = await client.get(
        f"/v1/billing/transactions?store_id={store_id}", headers=_auth(token)
    )
    assert len(by_store.json()) == 2

    other_store = await client.get(
        f"/v1/billing/transactions?store_id={uuid.uuid4()}",
        headers=_auth(token),
    )
    assert other_store.json() == []

    missing = await client.get(
        f"/v1/billing/transactions/{uuid.uuid4()}", headers=_auth(token)
    )
    assert missing.status_code == 404

    paginated = await client.get(
        "/v1/billing/transactions?limit=1&offset=1", headers=_auth(token)
    )
    assert paginated.status_code == 200
    assert len(paginated.json()) == 1


async def test_authorized_capture_flow(client):
    token = await register_and_login(client)
    _store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(
        client, api_key, amount_minor=200000, order_id="cap-1", return_url=None
    )

    body = json.dumps(
        {
            "event_id": "evt-auth-1",
            "type": "payment.authorized",
            "provider_payment_id": f"fake_pay_{payment['id']}",
        }
    ).encode()
    authorized = await client.post(
        "/v1/provider-callbacks/fake", content=body, headers=_signed(body)
    )
    assert authorized.status_code == 200

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "authorized"
    assert status.json()["authorized_at"] is not None

    captured = await client.post(
        f"/v1/payments/{payment['id']}/capture",
        headers={"X-API-Key": api_key},
    )
    assert captured.status_code == 200
    assert captured.json()["status"] == "succeeded"

    capture_again = await client.post(
        f"/v1/payments/{payment['id']}/capture",
        headers={"X-API-Key": api_key},
    )
    assert capture_again.status_code == 409

    cancel_succeeded = await client.post(
        f"/v1/payments/{payment['id']}/cancel",
        headers={"X-API-Key": api_key},
    )
    assert cancel_succeeded.status_code == 409


async def test_refund_failed_and_pending_provider(client, db_session, monkeypatch):
    token = await register_and_login(client)
    _store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(
        client, api_key, amount_minor=10000, order_id="rf-fail"
    )
    await pay_successfully(client, payment["id"])

    # Вручную создаём pending-возврат и присылаем событие refund.failed
    refund = Refund(
        payment_id=uuid.UUID(payment["id"]),
        amount_minor=2000,
        status=RefundStatus.PENDING,
        provider_refund_id="refund-fail-1",
    )
    db_session.add(refund)
    await db_session.commit()

    body = json.dumps(
        {
            "event_id": "evt-refund-fail",
            "type": "refund.failed",
            "provider_refund_id": "refund-fail-1",
        }
    ).encode()
    failed = await client.post(
        "/v1/provider-callbacks/fake", content=body, headers=_signed(body)
    )
    assert failed.status_code == 200

    await db_session.refresh(refund)
    assert refund.status == RefundStatus.FAILED

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "succeeded"

    # Провайдер вернул pending-возврат — платеж ждёт колбэка
    class PendingRefundProvider:
        name = "fake"

        async def create_refund(self, payment, refund):
            return ProviderRefundResult(
                provider_refund_id="refund-pending-1", status="pending"
            )

    monkeypatch.setattr(
        payments_service,
        "get_provider",
        lambda *args, **kwargs: PendingRefundProvider(),
    )

    pending = await client.post(
        f"/v1/refunds?payment_id={payment['id']}",
        headers={"X-API-Key": api_key},
        json={"amount_minor": 3000},
    )
    assert pending.status_code == 201
    assert pending.json()["status"] == "pending"

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "succeeded"

    success_body = json.dumps(
        {
            "event_id": "evt-refund-pending-ok",
            "type": "refund.succeeded",
            "provider_refund_id": "refund-pending-1",
        }
    ).encode()
    completed = await client.post(
        "/v1/provider-callbacks/fake",
        content=success_body,
        headers=_signed(success_body),
    )
    assert completed.status_code == 200
    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "partially_refunded"


async def test_store_and_webhook_edge_cases(client, monkeypatch):
    token = await register_and_login(client)
    store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(client, api_key, order_id="del-1", return_url=None)
    await pay_successfully(client, payment["id"])

    delete_with_payments = await client.delete(
        f"/v1/billing/merchants/{store_id}", headers=_auth(token)
    )
    assert delete_with_payments.status_code == 409

    patched = await client.patch(
        f"/v1/billing/merchants/{store_id}",
        headers=_auth(token),
        json={"website_url": "https://shop2.example.com"},
    )
    assert patched.status_code == 200
    assert str(patched.json()["website_url"]).startswith("https://shop2.example.com")

    endpoint = await client.post(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints",
        headers=_auth(token),
        json={"url": "http://127.0.0.1:9099/hook"},
    )
    assert endpoint.status_code == 201
    endpoint_id = endpoint.json()["id"]

    deleted = await client.delete(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints/{endpoint_id}",
        headers=_auth(token),
    )
    assert deleted.status_code == 200

    patch_missing = await client.patch(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints/{endpoint_id}",
        headers=_auth(token),
        json={"enabled": True},
    )
    assert patch_missing.status_code == 404

    delete_missing = await client.delete(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints/{endpoint_id}",
        headers=_auth(token),
    )
    assert delete_missing.status_code == 404

    monkeypatch.setattr(settings, "debug", False)
    unresolvable = await client.post(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints",
        headers=_auth(token),
        json={"url": "http://does-not-exist.invalid/hook"},
    )
    assert unresolvable.status_code == 400
    assert "resolve" in unresolvable.json()["detail"].lower()
    monkeypatch.setattr(settings, "debug", True)

    unknown_store_key = await client.post(
        f"/v1/billing/merchants/{uuid.uuid4()}/api-keys",
        headers=_auth(token),
        json={"name": "x"},
    )
    assert unknown_store_key.status_code == 404

    unknown_store_webhooks = await client.get(
        f"/v1/billing/merchants/{uuid.uuid4()}/webhook-endpoints",
        headers=_auth(token),
    )
    assert unknown_store_webhooks.status_code == 404


async def test_webhook_delivery_failure_and_disabled(client, db_session, monkeypatch):
    from services import webhooks

    token = await register_and_login(client)
    store_id, api_key = await setup_store_and_key(client, token)
    endpoint_resp = await client.post(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints",
        headers=_auth(token),
        json={"url": "http://127.0.0.1:9099/hook"},
    )
    assert endpoint_resp.status_code == 201
    endpoint_id = endpoint_resp.json()["id"]

    payment = await create_payment(client, api_key, order_id="wh-fail", return_url=None)
    await pay_successfully(client, payment["id"])

    class Response500:
        status_code = 500
        text = "server error"

    class Client500:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, *args, **kwargs):
            return Response500()

    monkeypatch.setattr(webhooks.httpx, "AsyncClient", Client500)

    delivery = await db_session.scalar(
        select(WebhookDelivery).where(WebhookDelivery.event_type == "payment.succeeded")
    )
    assert delivery is not None

    sent = await webhooks.process_pending_deliveries(db_session)
    assert sent == 0
    await db_session.refresh(delivery)
    assert delivery.status == WebhookDeliveryStatus.PENDING
    assert delivery.attempts == 1
    assert delivery.last_response_code == 500
    assert "HTTP 500" in (delivery.last_error or "")

    # Исчерпание попыток -> FAILED
    delivery.attempts = settings.webhook_max_attempts
    delivery.next_attempt_at = utcnow()
    await db_session.commit()
    await webhooks.process_pending_deliveries(db_session)
    await db_session.refresh(delivery)
    assert delivery.status == WebhookDeliveryStatus.FAILED

    # Выключенный эндпоинт -> доставка помечается FAILED
    payment2 = await create_payment(client, api_key, order_id="wh-off", return_url=None)
    await pay_successfully(client, payment2["id"])
    endpoint = await db_session.get(WebhookEndpoint, uuid.UUID(endpoint_id))
    endpoint.enabled = False
    await db_session.commit()

    pending = await db_session.scalar(
        select(WebhookDelivery).where(
            WebhookDelivery.status == WebhookDeliveryStatus.PENDING
        )
    )
    assert pending is not None
    await webhooks.process_pending_deliveries(db_session)
    await db_session.refresh(pending)
    assert pending.status == WebhookDeliveryStatus.FAILED
    assert "disabled" in (pending.last_error or "").lower()

    # Удалённый эндпоинт также не ломает обработку
    endpoint.enabled = True
    await db_session.commit()
    payment3 = await create_payment(client, api_key, order_id="wh-del", return_url=None)
    await pay_successfully(client, payment3["id"])
    pending2 = await db_session.scalar(
        select(WebhookDelivery).where(
            WebhookDelivery.status == WebhookDeliveryStatus.PENDING
        )
    )
    await db_session.delete(endpoint)
    await db_session.commit()
    # FK ON DELETE CASCADE удаляет и доставки
    remaining = await db_session.get(WebhookDelivery, pending2.id)
    assert remaining is None
