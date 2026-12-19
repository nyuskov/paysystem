import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.user import current_active_user
from api.v1.payments.schemas import (
    PaymentDetail,
    PaymentOutput,
)
from models.payment import MerchantStore, Payment, PaymentStatus
from models.user import User, get_async_session

router = APIRouter()


@router.get("/transactions", response_model=list[PaymentOutput])
async def get_merchant_transactions(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user),
    payment_status: PaymentStatus | None = Query(default=None, alias="status"),
    store_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    query = (
        select(Payment)
        .join(MerchantStore)
        .where(MerchantStore.owner_id == user.id)
        .order_by(Payment.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if payment_status is not None:
        query = query.where(Payment.status == payment_status)
    if store_id is not None:
        query = query.where(Payment.store_id == store_id)
    return list((await session.scalars(query)).all())


@router.get("/transactions/{payment_id}", response_model=PaymentDetail)
async def get_merchant_transaction(
    payment_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user),
):
    query = (
        select(Payment)
        .join(MerchantStore)
        .options(
            selectinload(Payment.events),
            selectinload(Payment.refunds),
        )
        .where(
            Payment.id == payment_id,
            MerchantStore.owner_id == user.id,
        )
    )
    payment = await session.scalar(query)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    return payment
