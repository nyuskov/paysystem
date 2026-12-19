import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.payments.schemas import CheckoutOutput, CheckoutSimulateInput
from core.config import settings
from models.payment import MerchantStore, Payment, PaymentStatus, utcnow
from models.user import get_async_session
from services import payments as payments_service
from services.payments import PaymentError, PaymentNotFound
from services.providers import (
    ProviderEvent,
    ProviderSignatureError,
    get_provider,
)

router = APIRouter()


def _can_simulate(payment: Payment) -> bool:
    return settings.debug and payment.provider == "fake"


async def _build_checkout(session: AsyncSession, payment: Payment) -> CheckoutOutput:
    store = await session.get(MerchantStore, payment.store_id)
    return CheckoutOutput(
        payment_id=payment.id,
        status=payment.status,
        amount_minor=payment.amount_minor,
        currency=payment.currency,
        order_id=payment.order_id,
        description=payment.description,
        store_name=store.name if store else "",
        return_url=payment.return_url,
        checkout_url=payment.checkout_url,
        can_simulate=_can_simulate(payment),
    )


@router.get("/checkout/{payment_id}", response_model=CheckoutOutput)
async def get_checkout(
    payment_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
):
    payment = await session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    return await _build_checkout(session, payment)


@router.post("/checkout/{payment_id}/simulate", response_model=CheckoutOutput)
async def simulate_checkout_payment(
    payment_id: uuid.UUID,
    data: CheckoutSimulateInput,
    session: AsyncSession = Depends(get_async_session),
):
    """Dev-эмуляция ответа эквайринга (только при PROVIDER=fake и DEBUG=true)."""
    if not settings.debug or settings.provider != "fake":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available")

    payment = await session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    if payment.status not in (
        PaymentStatus.CREATED,
        PaymentStatus.REQUIRES_ACTION,
        PaymentStatus.AUTHORIZED,
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Payment already processed")

    event = ProviderEvent(
        provider_event_id=f"sim_{uuid.uuid4()}",
        event_type="payment.succeeded" if data.success else "payment.failed",
        # Статус меняется тем же сервисным путём, что и у боевого эквайринга
        provider_payment_id=payment.provider_payment_id,
        payload={"simulated_at": utcnow().isoformat()},
    )
    try:
        updated = await payments_service.apply_provider_event(session, event)
    except PaymentError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    if updated is None:
        payment = await session.get(Payment, payment_id)
        if payment is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
        return await _build_checkout(session, payment)
    return await _build_checkout(session, updated)


@router.post("/provider-callbacks/{provider_name}")
async def provider_callback(
    provider_name: str,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
):
    try:
        provider = get_provider(provider_name)
    except Exception as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    raw_body = await request.body()
    headers = {key.lower(): value for key, value in request.headers.items()}
    try:
        event = provider.parse_callback(raw_body, headers)
    except ProviderSignatureError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc

    try:
        await payments_service.apply_provider_event(session, event)
    except PaymentNotFound as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    except PaymentError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc

    return {"received": True}
