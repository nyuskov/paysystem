import pytest

from models.payment import MerchantStore, PaymentStatus
from services import ledger
from services import payments as payments_service
from services.payments import (
    PaymentError,
    PaymentNotFound,
    apply_provider_event,
    cancel_payment,
    create_refund,
)
from services.providers import ProviderEvent
from tests.integration.helpers import (
    create_payment,
    register_and_login,
    setup_store_and_key,
)


async def test_provider_event_for_unknown_payment(client, db_session):
    event = ProviderEvent(
        provider_event_id="evt-missing",
        event_type="payment.succeeded",
        provider_payment_id="fake_pay_does-not-exist",
    )
    with pytest.raises(PaymentNotFound):
        await apply_provider_event(db_session, event)


async def test_invalid_status_transition_is_rejected(client, db_session):
    token = await register_and_login(client)
    _store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(client, api_key, order_id="trans-1", return_url=None)

    failed = ProviderEvent(
        provider_event_id="evt-fail-1",
        event_type="payment.failed",
        provider_payment_id=f"fake_pay_{payment['id']}",
    )
    await apply_provider_event(db_session, failed)

    succeeded = ProviderEvent(
        provider_event_id="evt-success-after-fail",
        event_type="payment.succeeded",
        provider_payment_id=f"fake_pay_{payment['id']}",
    )
    with pytest.raises(PaymentError) as exc_info:
        await apply_provider_event(db_session, succeeded)
    assert exc_info.value.status_code == 409
    await db_session.rollback()


async def test_duplicate_provider_event_with_new_id_no_double_credit(
    client, db_session
):
    token = await register_and_login(client)
    store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(
        client, api_key, amount_minor=100000, order_id="dup-1", return_url=None
    )

    for event_id in ("evt-dup-1", "evt-dup-2"):
        event = ProviderEvent(
            provider_event_id=event_id,
            event_type="payment.succeeded",
            provider_payment_id=f"fake_pay_{payment['id']}",
        )
        await apply_provider_event(db_session, event)

    balances = await ledger.get_balances(db_session, store_id)
    assert balances == {"RUB": 97500}

    from models.payment import Payment

    row = await db_session.get(Payment, payment["id"])
    assert row.status == PaymentStatus.SUCCEEDED


async def test_service_error_paths(client, db_session):
    token = await register_and_login(client)
    store_id, api_key = await setup_store_and_key(client, token)
    payment = await create_payment(
        client, api_key, amount_minor=10000, order_id="svc-1", return_url=None
    )

    # Неизвестный тип события провайдера
    unsupported = ProviderEvent(
        provider_event_id="evt-unsupported",
        event_type="payment.unknown",
        provider_payment_id=f"fake_pay_{payment['id']}",
    )
    with pytest.raises(PaymentError) as exc_info:
        await apply_provider_event(db_session, unsupported)
    assert exc_info.value.status_code == 400
    await db_session.rollback()

    store = await db_session.get(MerchantStore, store_id)
    import uuid

    payment_uuid = uuid.UUID(payment["id"])

    # Нулевой возврат отклоняется сервисом
    with pytest.raises(PaymentError) as exc_info:
        await create_refund(db_session, store, payment_uuid, 0)
    assert exc_info.value.status_code == 400
    await db_session.rollback()

    # Отмена успешного платежа запрещена
    succeeded_event = ProviderEvent(
        provider_event_id="evt-svc-success",
        event_type="payment.succeeded",
        provider_payment_id=f"fake_pay_{payment['id']}",
    )
    await apply_provider_event(db_session, succeeded_event)

    store = await db_session.get(MerchantStore, store_id)
    with pytest.raises(PaymentError) as exc_info:
        await cancel_payment(db_session, store, payment_uuid)
    assert exc_info.value.status_code == 409
    await db_session.rollback()

    # Прямой вызов сервиса с чужим store
    with pytest.raises(PaymentNotFound):
        await payments_service.get_store_payment(
            db_session,
            MerchantStore(
                id=uuid.uuid4(),
                name="x",
                website_url="https://x",
                owner_id=uuid.uuid4(),
            ),
            payment_uuid,
        )
