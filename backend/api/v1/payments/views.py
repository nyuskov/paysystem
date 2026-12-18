from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, insert
from core.user import current_active_user  # Импортируем вашу зависимость защиты
from models.user import User, get_async_session
from models.payment import Transaction, MerchantStore
from api.v1.payments.schemas import (
    MerchantStoreInput,
    MerchantStoreOutput,
    TransactionOutput,
)

router = APIRouter()


@router.get("/transactions", response_model=list[TransactionOutput])
async def get_merchant_transactions(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(
        current_active_user
    ),  # Роут заблокирован для неавторизованных!
):
    # Транзакции только магазинов текущего пользователя
    query = (
        select(Transaction)
        .join(MerchantStore)
        .where(MerchantStore.owner_id == user.id)
        .order_by(Transaction.created_at.desc())
    )

    result = await session.execute(query)
    transactions = result.scalars().all()

    return transactions


@router.get("/merchants", response_model=list[MerchantStoreOutput])
async def get_merchants(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(
        current_active_user
    ),  # Роут заблокирован для неавторизованных!
):
    # Находим все магазины текущего пользователя
    query = select(MerchantStore).where(MerchantStore.owner_id == user.id)

    result = await session.execute(query)
    merchants = result.scalars().all()

    return merchants


@router.post("/merchants", response_model=MerchantStoreOutput)
async def create_merchant(
    merchant_store: MerchantStoreInput,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(
        current_active_user
    ),  # Роут заблокирован для неавторизованных!
):
    # Находим все магазины текущего пользователя
    stmt = (
        insert(MerchantStore)
        .values(**merchant_store.model_dump(mode="json"), owner_id=user.id)
        .returning(MerchantStore)
    )

    result = await session.execute(stmt)
    await session.commit()
    merchant = result.scalar_one()

    return merchant
