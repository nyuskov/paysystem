import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from models.payment import (
    LedgerEntryType,
    MerchantStore,
    Payment,
    PaymentEvent,
    PaymentStatus,
    Refund,
    RefundStatus,
    utcnow,
)
from services import ledger, webhooks
from services.providers import ProviderEvent, get_provider


class PaymentError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class PaymentNotFound(PaymentError):
    def __init__(self) -> None:
        super().__init__("Payment not found", 404)


# Машина состояний платежа
ALLOWED_TRANSITIONS: dict[PaymentStatus, set[PaymentStatus]] = {
    PaymentStatus.CREATED: {
        PaymentStatus.REQUIRES_ACTION,
        PaymentStatus.AUTHORIZED,
        PaymentStatus.SUCCEEDED,
        PaymentStatus.FAILED,
        PaymentStatus.CANCELED,
    },
    PaymentStatus.REQUIRES_ACTION: {
        PaymentStatus.AUTHORIZED,
        PaymentStatus.SUCCEEDED,
        PaymentStatus.FAILED,
        PaymentStatus.CANCELED,
    },
    PaymentStatus.AUTHORIZED: {
        PaymentStatus.SUCCEEDED,
        PaymentStatus.FAILED,
        PaymentStatus.CANCELED,
    },
    PaymentStatus.SUCCEEDED: {
        PaymentStatus.PARTIALLY_REFUNDED,
        PaymentStatus.REFUNDED,
    },
    PaymentStatus.PARTIALLY_REFUNDED: {
        PaymentStatus.PARTIALLY_REFUNDED,
        PaymentStatus.REFUNDED,
    },
    PaymentStatus.FAILED: set(),
    PaymentStatus.CANCELED: set(),
    PaymentStatus.REFUNDED: set(),
}

WEBHOOK_EVENTS: dict[PaymentStatus, str] = {
    PaymentStatus.SUCCEEDED: "payment.succeeded",
    PaymentStatus.FAILED: "payment.failed",
    PaymentStatus.AUTHORIZED: "payment.authorized",
    PaymentStatus.CANCELED: "payment.canceled",
}


def payment_payload(payment: Payment) -> dict[str, Any]:
    return {
        "id": str(payment.id),
        "store_id": str(payment.store_id),
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "status": payment.status.value,
        "order_id": payment.order_id,
        "description": payment.description,
        "provider": payment.provider,
        "created_at": (payment.created_at.isoformat() if payment.created_at else None),
        "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
    }


def refund_payload(refund: Refund) -> dict[str, Any]:
    return {
        "id": str(refund.id),
        "payment_id": str(refund.payment_id),
        "amount_minor": refund.amount_minor,
        "status": refund.status.value,
        "reason": refund.reason,
    }


async def _record_event(
    session: AsyncSession,
    payment: Payment,
    event_type: str,
    from_status: PaymentStatus | None,
    to_status: PaymentStatus | None,
    provider_event_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> PaymentEvent:
    event = PaymentEvent(
        payment_id=payment.id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        provider_event_id=provider_event_id,
        payload=payload,
    )
    session.add(event)
    await session.flush()
    return event


def _assert_transition(payment: Payment, new_status: PaymentStatus) -> None:
    if (
        payment.status != new_status
        and new_status not in ALLOWED_TRANSITIONS[payment.status]
    ):
        raise PaymentError(
            f"Invalid status transition: "
            f"{payment.status.value} -> {new_status.value}",
            409,
        )


async def _set_status(
    session: AsyncSession,
    payment: Payment,
    new_status: PaymentStatus,
    event_type: str,
    *,
    provider_event_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    previous = payment.status
    _assert_transition(payment, new_status)
    payment.status = new_status

    if new_status == PaymentStatus.SUCCEEDED:
        payment.paid_at = utcnow()
        fee = payment.amount_minor * settings.platform_fee_bps // 10000
        payment.fee_amount_minor = fee
        payment.net_amount_minor = payment.amount_minor - fee
        await ledger.add_entry(
            session,
            store_id=payment.store_id,
            entry_type=LedgerEntryType.PAYMENT_CREDIT,
            amount_minor=payment.amount_minor,
            currency=payment.currency,
            payment_id=payment.id,
            description=f"Оплата {payment.order_id}",
        )
        if fee:
            await ledger.add_entry(
                session,
                store_id=payment.store_id,
                entry_type=LedgerEntryType.FEE,
                amount_minor=-fee,
                currency=payment.currency,
                payment_id=payment.id,
                description="Комиссия шлюза",
            )
    elif new_status == PaymentStatus.AUTHORIZED:
        payment.authorized_at = utcnow()
    elif new_status == PaymentStatus.CANCELED:
        payment.canceled_at = utcnow()

    await _record_event(
        session,
        payment,
        event_type,
        previous,
        new_status,
        provider_event_id=provider_event_id,
        payload=payload,
    )
    webhook_event = WEBHOOK_EVENTS.get(new_status)
    if webhook_event:
        await webhooks.enqueue_event(
            session, payment.store_id, webhook_event, payment_payload(payment)
        )


async def _get_by_idempotency(
    session: AsyncSession, store_id: uuid.UUID, idempotency_key: str
) -> Payment | None:
    return await session.scalar(
        select(Payment).where(
            Payment.store_id == store_id,
            Payment.idempotency_key == idempotency_key,
        )
    )


async def create_payment(
    session: AsyncSession,
    store: MerchantStore,
    *,
    amount_minor: int,
    currency: str,
    order_id: str,
    idempotency_key: str | None = None,
    description: str | None = None,
    return_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    customer_email: str | None = None,
    payment_method: str | None = None,
) -> Payment:
    key = (idempotency_key or f"order:{order_id}")[:100]

    existing = await _get_by_idempotency(session, store.id, key)
    if existing is not None:
        return existing

    provider = get_provider()
    payment = Payment(
        store_id=store.id,
        amount_minor=amount_minor,
        currency=currency,
        status=PaymentStatus.CREATED,
        order_id=order_id,
        idempotency_key=key,
        description=description,
        extra_metadata=metadata,
        return_url=return_url,
        provider=provider.name,
        customer_email=customer_email,
        payment_method=payment_method,
    )
    session.add(payment)
    await session.flush()
    await _record_event(
        session, payment, "payment.created", None, PaymentStatus.CREATED
    )

    result = await provider.create_payment(payment)
    payment.provider_payment_id = result.provider_payment_id
    payment.checkout_url = result.checkout_url
    await _set_status(
        session,
        payment,
        PaymentStatus.REQUIRES_ACTION,
        "payment.requires_action",
    )

    try:
        await session.commit()
    except IntegrityError:
        # Гонка параллельных запросов с одним idempotency key
        await session.rollback()
        existing = await _get_by_idempotency(session, store.id, key)
        if existing is not None:
            return existing
        raise

    return payment


async def apply_provider_event(
    session: AsyncSession, event: ProviderEvent
) -> Payment | None:
    """Применяет событие эквайринга. Идемпотентно по provider_event_id."""
    if event.provider_event_id:
        already = await session.scalar(
            select(PaymentEvent.id).where(
                PaymentEvent.provider_event_id == event.provider_event_id
            )
        )
        if already is not None:
            return None

    try:
        if event.event_type.startswith("refund."):
            refund = await session.scalar(
                select(Refund)
                .where(Refund.provider_refund_id == event.provider_refund_id)
                .with_for_update()
            )
            if refund is None:
                raise PaymentNotFound()
            payment = await session.scalar(
                select(Payment).where(Payment.id == refund.payment_id).with_for_update()
            )
            if payment is None:
                raise PaymentNotFound()
            refund_status = (
                RefundStatus.SUCCEEDED
                if event.event_type == "refund.succeeded"
                else RefundStatus.FAILED
            )
            await _apply_refund_status(
                session,
                payment,
                refund,
                refund_status,
                provider_event_id=event.provider_event_id,
                payload=event.payload,
            )
            await session.commit()
            return payment

        payment = await session.scalar(
            select(Payment)
            .where(Payment.provider_payment_id == event.provider_payment_id)
            .with_for_update()
        )
        if payment is None:
            raise PaymentNotFound()

        mapping = {
            "payment.succeeded": PaymentStatus.SUCCEEDED,
            "payment.failed": PaymentStatus.FAILED,
            "payment.authorized": PaymentStatus.AUTHORIZED,
            "payment.canceled": PaymentStatus.CANCELED,
        }
        new_status = mapping.get(event.event_type)
        if new_status is None:
            raise PaymentError(f"Unsupported provider event: {event.event_type}", 400)

        if payment.status == new_status:
            # Повтор с новым id события: фиксируем, но не дублируем начисления
            await _record_event(
                session,
                payment,
                event.event_type,
                payment.status,
                new_status,
                provider_event_id=event.provider_event_id,
                payload=event.payload,
            )
        else:
            await _set_status(
                session,
                payment,
                new_status,
                event.event_type,
                provider_event_id=event.provider_event_id,
                payload=event.payload,
            )
        await session.commit()
        return payment
    except IntegrityError:
        # Гонка: тот же provider_event_id пришёл параллельно
        await session.rollback()
        return None


async def capture_payment(
    session: AsyncSession, store: MerchantStore, payment_id: uuid.UUID
) -> Payment:
    payment = await get_store_payment(session, store, payment_id, lock=True)
    if payment.status != PaymentStatus.AUTHORIZED:
        raise PaymentError("Payment must be authorized before capture", 409)
    provider = get_provider(payment.provider)
    await provider.capture_payment(payment)
    await _set_status(session, payment, PaymentStatus.SUCCEEDED, "payment.succeeded")
    await session.commit()
    return payment


async def cancel_payment(
    session: AsyncSession, store: MerchantStore, payment_id: uuid.UUID
) -> Payment:
    payment = await get_store_payment(session, store, payment_id, lock=True)
    if payment.status not in (
        PaymentStatus.CREATED,
        PaymentStatus.REQUIRES_ACTION,
        PaymentStatus.AUTHORIZED,
    ):
        raise PaymentError("Payment cannot be canceled in current status", 409)
    provider = get_provider(payment.provider)
    await provider.cancel_payment(payment)
    await _set_status(session, payment, PaymentStatus.CANCELED, "payment.canceled")
    await session.commit()
    return payment


async def _apply_refund_status(
    session: AsyncSession,
    payment: Payment,
    refund: Refund,
    new_status: RefundStatus,
    *,
    provider_event_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    if refund.status == new_status and new_status != RefundStatus.PENDING:
        return

    previous_payment_status = payment.status
    refund.status = new_status

    if new_status == RefundStatus.SUCCEEDED:
        await ledger.add_entry(
            session,
            store_id=payment.store_id,
            entry_type=LedgerEntryType.REFUND_DEBIT,
            amount_minor=-refund.amount_minor,
            currency=payment.currency,
            payment_id=payment.id,
            refund_id=refund.id,
            description=f"Возврат по {payment.order_id}",
        )
        await session.flush()
        total_refunded = await session.scalar(
            select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
                Refund.payment_id == payment.id,
                Refund.status == RefundStatus.SUCCEEDED,
            )
        )
        payment.status = (
            PaymentStatus.REFUNDED
            if int(total_refunded or 0) >= payment.amount_minor
            else PaymentStatus.PARTIALLY_REFUNDED
        )
        await _record_event(
            session,
            payment,
            "refund.succeeded",
            previous_payment_status,
            payment.status,
            provider_event_id=provider_event_id,
            payload=payload,
        )
        await webhooks.enqueue_event(
            session, payment.store_id, "refund.succeeded", refund_payload(refund)
        )
    else:
        await _record_event(
            session,
            payment,
            "refund.failed",
            previous_payment_status,
            payment.status,
            provider_event_id=provider_event_id,
            payload=payload,
        )
        await webhooks.enqueue_event(
            session, payment.store_id, "refund.failed", refund_payload(refund)
        )


async def create_refund(
    session: AsyncSession,
    store: MerchantStore,
    payment_id: uuid.UUID,
    amount_minor: int,
    reason: str | None = None,
) -> Refund:
    if amount_minor <= 0:
        raise PaymentError("amount_minor must be positive", 400)

    payment = await get_store_payment(session, store, payment_id, lock=True)
    if payment.status not in (
        PaymentStatus.SUCCEEDED,
        PaymentStatus.PARTIALLY_REFUNDED,
    ):
        raise PaymentError("Payment cannot be refunded in current status", 409)

    refunded = await session.scalar(
        select(func.coalesce(func.sum(Refund.amount_minor), 0)).where(
            Refund.payment_id == payment.id,
            Refund.status.in_([RefundStatus.PENDING, RefundStatus.SUCCEEDED]),
        )
    )
    if amount_minor > payment.amount_minor - int(refunded or 0):
        raise PaymentError("Refund amount exceeds remaining amount", 400)

    refund = Refund(
        payment_id=payment.id,
        amount_minor=amount_minor,
        reason=reason,
        status=RefundStatus.PENDING,
    )
    session.add(refund)
    await session.flush()

    provider = get_provider(payment.provider)
    result = await provider.create_refund(payment, refund)
    refund.provider_refund_id = result.provider_refund_id
    if result.status == "succeeded":
        await _apply_refund_status(session, payment, refund, RefundStatus.SUCCEEDED)

    await session.commit()
    return refund


async def get_store_payment(
    session: AsyncSession,
    store: MerchantStore,
    payment_id: uuid.UUID,
    *,
    lock: bool = False,
) -> Payment:
    query = select(Payment).where(
        Payment.id == payment_id, Payment.store_id == store.id
    )
    if lock:
        query = query.with_for_update()
    payment = await session.scalar(query)
    if payment is None:
        raise PaymentNotFound()
    return payment
