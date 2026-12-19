import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.payments.deps import get_store_by_api_key
from api.v1.payments.schemas import (
    BalanceOutput,
    PaymentCreated,
    PaymentInput,
    PaymentOutput,
    RefundInput,
    RefundOutput,
)
from models.payment import MerchantStore, Payment, PaymentStatus, Refund
from models.user import get_async_session
from services import ledger as ledger_service
from services import payments as payments_service
from services.payments import PaymentError

router = APIRouter()


def _raise_payment_error(exc: PaymentError) -> None:
    raise HTTPException(exc.status_code, exc.message) from exc


@router.post(
    "/payments",
    response_model=PaymentCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_payment(
    data: PaymentInput,
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", max_length=100
    ),
):
    if data.return_url:
        site_host = urlparse(store.website_url).hostname
        if data.return_url.host != site_host:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "return_url host mismatch")

    try:
        return await payments_service.create_payment(
            session,
            store,
            amount_minor=data.amount_minor,
            currency=data.currency,
            order_id=data.order_id,
            idempotency_key=idempotency_key,
            description=data.description,
            return_url=str(data.return_url) if data.return_url else None,
            metadata=data.metadata,
            customer_email=data.customer_email,
            payment_method=data.payment_method,
        )
    except PaymentError as exc:
        _raise_payment_error(exc)


@router.get("/payments", response_model=list[PaymentOutput])
async def list_payments(
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
    payment_status: PaymentStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    query = (
        select(Payment)
        .where(Payment.store_id == store.id)
        .order_by(Payment.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if payment_status is not None:
        query = query.where(Payment.status == payment_status)
    return list((await session.scalars(query)).all())


@router.get("/payments/{payment_id}", response_model=PaymentOutput)
async def get_payment(
    payment_id: uuid.UUID,
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    try:
        return await payments_service.get_store_payment(session, store, payment_id)
    except PaymentError as exc:
        _raise_payment_error(exc)


@router.post("/payments/{payment_id}/capture", response_model=PaymentOutput)
async def capture_payment(
    payment_id: uuid.UUID,
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    try:
        return await payments_service.capture_payment(session, store, payment_id)
    except PaymentError as exc:
        _raise_payment_error(exc)


@router.post("/payments/{payment_id}/cancel", response_model=PaymentOutput)
async def cancel_payment(
    payment_id: uuid.UUID,
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    try:
        return await payments_service.cancel_payment(session, store, payment_id)
    except PaymentError as exc:
        _raise_payment_error(exc)


@router.post(
    "/refunds",
    response_model=RefundOutput,
    status_code=status.HTTP_201_CREATED,
)
async def create_refund(
    data: RefundInput,
    payment_id: uuid.UUID = Query(...),
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    try:
        return await payments_service.create_refund(
            session,
            store,
            payment_id,
            data.amount_minor,
            reason=data.reason,
        )
    except PaymentError as exc:
        _raise_payment_error(exc)


@router.get("/refunds", response_model=list[RefundOutput])
async def list_refunds(
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
    payment_id: uuid.UUID | None = Query(default=None),
):
    query = (
        select(Refund)
        .join(Payment, Refund.payment_id == Payment.id)
        .where(Payment.store_id == store.id)
        .order_by(Refund.created_at.desc())
    )
    if payment_id is not None:
        query = query.where(Refund.payment_id == payment_id)
    return list((await session.scalars(query)).all())


@router.get("/refunds/{refund_id}", response_model=RefundOutput)
async def get_refund(
    refund_id: uuid.UUID,
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    refund = await session.scalar(
        select(Refund)
        .join(Payment, Refund.payment_id == Payment.id)
        .where(Refund.id == refund_id, Payment.store_id == store.id)
    )
    if refund is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Refund not found")
    return refund


@router.get("/balance", response_model=BalanceOutput)
async def get_balance(
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    balances = await ledger_service.get_balances(session, store.id)
    return BalanceOutput(store_id=store.id, balances=balances)
