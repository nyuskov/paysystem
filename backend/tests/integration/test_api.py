import json

from sqlalchemy import select

from core.config import settings
from core.security import hmac_sha256_hex, verify_webhook_signature
from models.payment import WebhookDelivery, WebhookDeliveryStatus
from tests.integration.helpers import (
    create_api_key,
    create_payment,
    create_store,
    pay_successfully,
    register_and_login,
    setup_store_and_key,
)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_auth_and_store_management(client):
    token = await register_and_login(client)

    duplicate = await client.post(
        "/v1/auth/register",
        json={"email": "merchant@test.ru", "password": "secret12345"},
    )
    assert duplicate.status_code == 400

    me = await client.get("/v1/users/me", headers=_auth(token))
    assert me.status_code == 200
    assert me.json()["email"] == "merchant@test.ru"

    store_id = await create_store(client, token, name="Shop A")
    stores = await client.get("/v1/billing/merchants", headers=_auth(token))
    assert stores.status_code == 200
    assert len(stores.json()) == 1
    assert stores.json()[0]["name"] == "Shop A"

    store = await client.get(f"/v1/billing/merchants/{store_id}", headers=_auth(token))
    assert store.status_code == 200

    patched = await client.patch(
        f"/v1/billing/merchants/{store_id}",
        headers=_auth(token),
        json={"name": "Shop B"},
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Shop B"

    deleted = await client.delete(
        f"/v1/billing/merchants/{store_id}", headers=_auth(token)
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}

    missing = await client.get(
        f"/v1/billing/merchants/{store_id}", headers=_auth(token)
    )
    assert missing.status_code == 404


async def test_api_keys_lifecycle_and_auth(client):
    token = await register_and_login(client)
    store_id = await create_store(client, token)

    created = await create_api_key(client, token, store_id, name="prod")
    assert created["api_key"].startswith("sk_live_")
    assert created["api_key"].startswith(created["key_prefix"])

    test_key = await create_api_key(
        client, token, store_id, name="test", livemode=False
    )
    assert test_key["api_key"].startswith("sk_test_")

    listed = await client.get(
        f"/v1/billing/merchants/{store_id}/api-keys", headers=_auth(token)
    )
    assert listed.status_code == 200
    items = listed.json()
    assert len(items) == 2
    assert all("api_key" not in item for item in items)

    no_key = await client.get("/v1/balance")
    assert no_key.status_code == 401
    bad_key = await client.get("/v1/balance", headers={"X-API-Key": "sk_live_bad"})
    assert bad_key.status_code == 401

    ok = await client.get(
        "/v1/balance", headers={"Authorization": f"Bearer {created['api_key']}"}
    )
    assert ok.status_code == 200

    revoked = await client.delete(
        f"/v1/billing/merchants/{store_id}/api-keys/{created['id']}",
        headers=_auth(token),
    )
    assert revoked.status_code == 200
    assert revoked.json()["revoked_at"] is not None

    after_revoke = await client.get(
        "/v1/balance", headers={"X-API-Key": created["api_key"]}
    )
    assert after_revoke.status_code == 401

    missing_key = await client.delete(
        f"/v1/billing/merchants/{store_id}/api-keys/00000000-0000-0000-0000-000000000000",
        headers=_auth(token),
    )
    assert missing_key.status_code == 404


async def test_payment_success_flow_idempotency_and_dashboard(client):
    token = await register_and_login(client)
    store_id, api_key = await setup_store_and_key(client, token)

    payment = await create_payment(
        client,
        api_key,
        amount_minor=100000,
        order_id="order-1",
        order_key="idem-1",
    )
    assert payment["status"] == "requires_action"
    assert payment["amount_minor"] == 100000
    assert f"/pay/{payment['id']}" in payment["checkout_url"]

    # Повтор с тем же Idempotency-Key возвращает тот же платёж
    repeated = await create_payment(
        client,
        api_key,
        amount_minor=100000,
        order_id="order-1",
        order_key="idem-1",
    )
    assert repeated["id"] == payment["id"]

    checkout = await client.get(f"/v1/checkout/{payment['id']}")
    assert checkout.status_code == 200
    checkout_data = checkout.json()
    assert checkout_data["store_name"] == "Test Store"
    assert checkout_data["can_simulate"] is True
    assert checkout_data["amount_minor"] == 100000

    paid = await pay_successfully(client, payment["id"])
    assert paid["status"] == "succeeded"

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.status_code == 200
    data = status.json()
    assert data["status"] == "succeeded"
    assert data["fee_amount_minor"] == 2500
    assert data["net_amount_minor"] == 97500
    assert data["paid_at"] is not None

    balance = await client.get("/v1/balance", headers={"X-API-Key": api_key})
    assert balance.json() == {"store_id": store_id, "balances": {"RUB": 97500}}

    again = await client.post(
        f"/v1/checkout/{payment['id']}/simulate", json={"success": True}
    )
    assert again.status_code == 409

    listed = await client.get(
        "/v1/payments?status=succeeded", headers={"X-API-Key": api_key}
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [payment["id"]]

    dashboard = await client.get("/v1/billing/transactions", headers=_auth(token))
    assert dashboard.status_code == 200
    assert len(dashboard.json()) == 1

    detail = await client.get(
        f"/v1/billing/transactions/{payment['id']}", headers=_auth(token)
    )
    assert detail.status_code == 200
    detail_data = detail.json()
    event_types = {event["event_type"] for event in detail_data["events"]}
    assert {"payment.created", "payment.requires_action", "payment.succeeded"} <= (
        event_types
    )
    assert detail_data["refunds"] == []

    store_balance = await client.get(
        f"/v1/billing/merchants/{store_id}/balance", headers=_auth(token)
    )
    assert store_balance.json()["balances"] == {"RUB": 97500}


async def test_payment_validation_failure_cancel_and_capture(client):
    token = await register_and_login(client)
    _store_id, api_key = await setup_store_and_key(client, token)

    bad_return = await client.post(
        "/v1/payments",
        headers={"X-API-Key": api_key},
        json={
            "amount_minor": 1000,
            "currency": "RUB",
            "order_id": "bad-return",
            "return_url": "https://evil.example.org/thanks",
        },
    )
    assert bad_return.status_code == 400

    zero_amount = await client.post(
        "/v1/payments",
        headers={"X-API-Key": api_key},
        json={"amount_minor": 0, "currency": "RUB", "order_id": "zero"},
    )
    assert zero_amount.status_code == 422

    failed_payment = await create_payment(
        client, api_key, order_id="fail-1", return_url=None
    )
    failed = await client.post(
        f"/v1/checkout/{failed_payment['id']}/simulate",
        json={"success": False},
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"

    payment = await create_payment(
        client, api_key, order_id="cancel-1", return_url=None
    )
    canceled = await client.post(
        f"/v1/payments/{payment['id']}/cancel",
        headers={"X-API-Key": api_key},
    )
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "canceled"

    cancel_again = await client.post(
        f"/v1/payments/{payment['id']}/cancel",
        headers={"X-API-Key": api_key},
    )
    assert cancel_again.status_code == 409

    capture = await client.post(
        f"/v1/payments/{payment['id']}/capture",
        headers={"X-API-Key": api_key},
    )
    assert capture.status_code == 409

    not_found = await client.get(
        "/v1/payments/00000000-0000-0000-0000-000000000000",
        headers={"X-API-Key": api_key},
    )
    assert not_found.status_code == 404


async def test_refunds_flow(client):
    token = await register_and_login(client)
    _store_id, api_key = await setup_store_and_key(client, token)

    payment = await create_payment(
        client, api_key, amount_minor=100000, order_id="refund-1"
    )
    await pay_successfully(client, payment["id"])

    partial = await client.post(
        f"/v1/refunds?payment_id={payment['id']}",
        headers={"X-API-Key": api_key},
        json={"amount_minor": 40000, "reason": "partial"},
    )
    assert partial.status_code == 201
    assert partial.json()["status"] == "succeeded"

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "partially_refunded"

    balance = await client.get("/v1/balance", headers={"X-API-Key": api_key})
    assert balance.json()["balances"]["RUB"] == 57500

    refunds = await client.get(
        f"/v1/refunds?payment_id={payment['id']}",
        headers={"X-API-Key": api_key},
    )
    assert refunds.status_code == 200
    assert len(refunds.json()) == 1

    refund_item = await client.get(
        f"/v1/refunds/{partial.json()['id']}",
        headers={"X-API-Key": api_key},
    )
    assert refund_item.status_code == 200

    remaining = await client.post(
        f"/v1/refunds?payment_id={payment['id']}",
        headers={"X-API-Key": api_key},
        json={"amount_minor": 60000},
    )
    assert remaining.status_code == 201

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "refunded"

    after_full = await client.get("/v1/balance", headers={"X-API-Key": api_key})
    assert after_full.json()["balances"]["RUB"] == -2500

    refunded_again = await client.post(
        f"/v1/refunds?payment_id={payment['id']}",
        headers={"X-API-Key": api_key},
        json={"amount_minor": 100},
    )
    assert refunded_again.status_code == 409

    pending_payment = await create_payment(
        client, api_key, amount_minor=5000, order_id="refund-pending"
    )
    pending_refund = await client.post(
        f"/v1/refunds?payment_id={pending_payment['id']}",
        headers={"X-API-Key": api_key},
        json={"amount_minor": 100},
    )
    assert pending_refund.status_code == 409

    over_payment = await create_payment(
        client, api_key, amount_minor=5000, order_id="refund-over"
    )
    await pay_successfully(client, over_payment["id"])
    over_refund = await client.post(
        f"/v1/refunds?payment_id={over_payment['id']}",
        headers={"X-API-Key": api_key},
        json={"amount_minor": 6000},
    )
    assert over_refund.status_code == 400

    invalid_again = await client.get(
        "/v1/refunds/00000000-0000-0000-0000-000000000000",
        headers={"X-API-Key": api_key},
    )
    assert invalid_again.status_code == 404


async def test_provider_callback_signature_and_idempotency(client):
    token = await register_and_login(client)
    _store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(client, api_key, order_id="cb-1", return_url=None)

    body = json.dumps(
        {
            "event_id": "evt-1",
            "type": "payment.succeeded",
            "provider_payment_id": f"fake_pay_{payment['id']}",
        }
    ).encode()
    secret = settings.provider_webhook_secret.get_secret_value()
    signature = hmac_sha256_hex(secret, body)

    bad = await client.post(
        "/v1/provider-callbacks/fake",
        content=body,
        headers={"X-Provider-Signature": "sha256=bad"},
    )
    assert bad.status_code == 401

    unknown_provider = await client.post("/v1/provider-callbacks/unknown", content=body)
    assert unknown_provider.status_code == 404

    good = await client.post(
        "/v1/provider-callbacks/fake",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Provider-Signature": f"sha256={signature}",
        },
    )
    assert good.status_code == 200
    assert good.json() == {"received": True}

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "succeeded"

    balance_before = (
        await client.get("/v1/balance", headers={"X-API-Key": api_key})
    ).json()["balances"]["RUB"]
    assert balance_before == 97500

    # Повтор того же события провайдера — идемпотентно
    replay = await client.post(
        "/v1/provider-callbacks/fake",
        content=body,
        headers={"X-Provider-Signature": f"sha256={signature}"},
    )
    assert replay.status_code == 200
    balance_after = (
        await client.get("/v1/balance", headers={"X-API-Key": api_key})
    ).json()["balances"]["RUB"]
    assert balance_after == balance_before

    # Новое событие о том же статусе не дублирует начисления
    body2 = json.dumps(
        {
            "event_id": "evt-2",
            "type": "payment.succeeded",
            "provider_payment_id": f"fake_pay_{payment['id']}",
        }
    ).encode()
    signature2 = hmac_sha256_hex(secret, body2)
    second = await client.post(
        "/v1/provider-callbacks/fake",
        content=body2,
        headers={"X-Provider-Signature": f"sha256={signature2}"},
    )
    assert second.status_code == 200
    balance_final = (
        await client.get("/v1/balance", headers={"X-API-Key": api_key})
    ).json()["balances"]["RUB"]
    assert balance_final == balance_before

    unknown_payment_body = json.dumps(
        {
            "event_id": "evt-unknown",
            "type": "payment.succeeded",
            "provider_payment_id": "fake_pay_unknown",
        }
    ).encode()
    unknown_sig = hmac_sha256_hex(secret, unknown_payment_body)
    unknown_payment = await client.post(
        "/v1/provider-callbacks/fake",
        content=unknown_payment_body,
        headers={"X-Provider-Signature": f"sha256={unknown_sig}"},
    )
    assert unknown_payment.status_code == 404


async def test_refund_callback_event(client, db_session):
    from models.payment import Payment, Refund, RefundStatus

    token = await register_and_login(client)
    _store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(
        client, api_key, amount_minor=10000, order_id="refund-cb"
    )
    await pay_successfully(client, payment["id"])

    payment_row = await db_session.get(Payment, payment["id"])
    refund = Refund(
        payment_id=payment_row.id,
        amount_minor=2000,
        status=RefundStatus.PENDING,
        provider_refund_id="refund-provider-1",
    )
    db_session.add(refund)
    await db_session.commit()

    body = json.dumps(
        {
            "event_id": "evt-refund-1",
            "type": "refund.succeeded",
            "provider_refund_id": "refund-provider-1",
        }
    ).encode()
    secret = settings.provider_webhook_secret.get_secret_value()
    signature = hmac_sha256_hex(secret, body)

    response = await client.post(
        "/v1/provider-callbacks/fake",
        content=body,
        headers={"X-Provider-Signature": f"sha256={signature}"},
    )
    assert response.status_code == 200

    status = await client.get(
        f"/v1/payments/{payment['id']}", headers={"X-API-Key": api_key}
    )
    assert status.json()["status"] == "partially_refunded"

    balance = await client.get("/v1/balance", headers={"X-API-Key": api_key})
    # 10000 - 2.5% комиссии = 9750, минус возврат 2000
    assert balance.json()["balances"]["RUB"] == 7750


async def test_webhook_endpoint_validation_and_delivery(
    client, db_session, monkeypatch
):
    from services import webhooks

    token = await register_and_login(client)
    store_id, api_key = await setup_store_and_key(client, token)

    # В DEBUG=true локальные адреса разрешены
    endpoint_resp = await client.post(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints",
        headers=_auth(token),
        json={"url": "http://127.0.0.1:9099/hook"},
    )
    assert endpoint_resp.status_code == 201
    endpoint = endpoint_resp.json()
    assert endpoint["secret"].startswith("whsec_")

    endpoints = await client.get(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints",
        headers=_auth(token),
    )
    assert len(endpoints.json()) == 1

    # С DEBUG=false внутренние адреса запрещены (SSRF-защита)
    monkeypatch.setattr(settings, "debug", False)
    blocked = await client.post(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints",
        headers=_auth(token),
        json={"url": "http://127.0.0.1:9099/hook"},
    )
    assert blocked.status_code == 400
    monkeypatch.setattr(settings, "debug", True)

    payment = await create_payment(client, api_key, order_id="wh-1", return_url=None)
    await pay_successfully(client, payment["id"])

    deliveries = (
        await db_session.scalars(
            select(WebhookDelivery).where(
                WebhookDelivery.event_type == "payment.succeeded"
            )
        )
    ).all()
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery.status == WebhookDeliveryStatus.PENDING
    assert delivery.payload["data"]["order_id"] == "wh-1"

    captured: dict = {}

    class FakeResponse:
        status_code = 200
        text = "ok"

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, content=None, headers=None):
            captured["url"] = url
            captured["content"] = content
            captured["headers"] = headers or {}
            return FakeResponse()

    monkeypatch.setattr(webhooks.httpx, "AsyncClient", FakeAsyncClient)

    sent = await webhooks.process_pending_deliveries(db_session)
    assert sent == 1
    assert captured["url"] == "http://127.0.0.1:9099/hook"
    assert captured["headers"]["X-Webhook-Event"] == "payment.succeeded"

    signature_header = captured["headers"]["X-Webhook-Signature"]
    assert verify_webhook_signature(
        endpoint["secret"],
        signature_header,
        captured["content"],
        tolerance_seconds=settings.webhook_signature_tolerance_seconds,
    )

    await db_session.refresh(delivery)
    assert delivery.status == WebhookDeliveryStatus.DELIVERED
    assert delivery.attempts == 1
    assert delivery.last_response_code == 200
    assert delivery.delivered_at is not None

    # Ошибка доставки → попытка не удалась, запланирован ретрай
    payment2 = await create_payment(client, api_key, order_id="wh-2", return_url=None)
    await pay_successfully(client, payment2["id"])
    deliveries2 = (
        await db_session.scalars(
            select(WebhookDelivery).where(
                WebhookDelivery.status == WebhookDeliveryStatus.PENDING
            )
        )
    ).all()
    assert len(deliveries2) == 1

    class FailingAsyncClient(FakeAsyncClient):
        async def post(self, url, content=None, headers=None):
            raise webhooks.httpx.ConnectError("connection refused")

    monkeypatch.setattr(webhooks.httpx, "AsyncClient", FailingAsyncClient)
    sent_failed = await webhooks.process_pending_deliveries(db_session)
    assert sent_failed == 0
    failed_delivery = deliveries2[0]
    await db_session.refresh(failed_delivery)
    assert failed_delivery.status == WebhookDeliveryStatus.PENDING
    assert failed_delivery.attempts == 1
    assert failed_delivery.next_attempt_at > failed_delivery.created_at
    assert "ConnectError" in (failed_delivery.last_error or "")

    # Выключение/удаление эндпоинта
    toggled = await client.patch(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints/{endpoint['id']}",
        headers=_auth(token),
        json={"enabled": False},
    )
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is False

    removed = await client.delete(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints/{endpoint['id']}",
        headers=_auth(token),
    )
    assert removed.status_code == 200

    missing = await client.delete(
        f"/v1/billing/merchants/{store_id}/webhook-endpoints/{endpoint['id']}",
        headers=_auth(token),
    )
    assert missing.status_code == 404
