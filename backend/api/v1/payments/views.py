from urllib.parse import urlparse
import uuid
import hashlib
import hmac
import json
import httpx


from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from fastapi.security import APIKeyHeader
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, insert
from core.user import current_active_user  # Импортируем вашу зависимость защиты
from models.user import User, get_async_session
from models.payment import PaymentStatus, Transaction, MerchantStore
from api.v1.payments.schemas import (
    MerchantStoreInput,
    MerchantStoreOutput,
    TransactionCreated,
    TransactionInput,
    TransactionOutput,
    TransactionPayInput,
)

router = APIRouter()

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def build_payment_url(transaction_id: uuid.UUID) -> str:
    return f"/pay/{transaction_id}"


def sign_webhook(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def send_webhook(
    url: str,
    api_key: str,
    payload: dict,
) -> None:
    body = json.dumps(payload, default=str).encode()
    headers = {
        "Content-Type": "application/json",
        "X-Signature": sign_webhook(api_key, body),
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(url, content=body, headers=headers)
    except Exception as exc:
        # Вебхук не должен ломать ответ API
        print(f"Webhook failed: {exc}")


async def get_store_by_api_key(
    api_key: str | None = Depends(api_key_header),
    session: AsyncSession = Depends(get_async_session),
) -> MerchantStore:
    """Авторизация сервер-сервер для сайта мерчанта по секретному ключу."""
    if not api_key:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "API key required (X-API-Key)"
        )
    store = await session.scalar(
        select(MerchantStore).where(MerchantStore.api_key == api_key)
    )
    if store is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return store


def to_transaction_created(tx: Transaction) -> TransactionCreated:
    return TransactionCreated(
        **TransactionOutput.model_validate(tx).model_dump(),
        payment_url=build_payment_url(tx.id),
    )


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


@router.get("/transactions/{transaction_id}", response_model=TransactionOutput)
async def get_merchant_transaction(
    transaction_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user),
):
    # Транзакция только из магазина текущего пользователя
    query = (
        select(Transaction)
        .join(MerchantStore)
        .where(
            Transaction.id == transaction_id,
            MerchantStore.owner_id == user.id,
        )
    )
    transaction = await session.scalar(query)
    if transaction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transaction not found")
    return transaction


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


@router.post(
    "/payments",
    response_model=TransactionCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_payment(
    data: TransactionInput,
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    # Идемпотентность: тот же order_id возвращает ту же оплату
    existing = await session.scalar(
        select(Transaction).where(
            Transaction.store_id == store.id,
            Transaction.order_id == data.order_id,
        )
    )
    if existing is not None:
        return to_transaction_created(existing)

    if data.return_url:
        site_host = urlparse(store.website_url).hostname
        if data.return_url.host != site_host:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "return_url host mismatch")

    stmt = (
        insert(Transaction)
        .values(**data.model_dump(mode="json"), store_id=store.id)
        .returning(Transaction)
    )
    transaction: Transaction | None = None
    try:
        transaction = (await session.execute(stmt)).scalar_one()
        await session.commit()
    except IntegrityError:
        # Гонка: параллельный запрос успел создать ту же транзакцию
        await session.rollback()
        transaction = await session.scalar(
            select(Transaction).where(
                Transaction.store_id == store.id,
                Transaction.order_id == data.order_id,
            )
        )
        if transaction is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Duplicate order_id")

    if transaction is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Transaction not created")
    return to_transaction_created(transaction)


@router.get("/payments/{transaction_id}", response_model=TransactionOutput)
async def get_payment_status(
    transaction_id: uuid.UUID,
    store: MerchantStore = Depends(get_store_by_api_key),
    session: AsyncSession = Depends(get_async_session),
):
    transaction = await session.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.store_id == store.id,
        )
    )
    if transaction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transaction not found")
    return transaction


@router.post("/payments/{transaction_id}/pay", response_model=TransactionOutput)
async def pay_transaction(
    transaction_id: uuid.UUID,
    data: TransactionPayInput,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_async_session),
):
    transaction = await session.scalar(
        select(Transaction).where(Transaction.id == transaction_id).with_for_update()
    )
    if transaction is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transaction not found")
    if transaction.status != PaymentStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Transaction already processed")

    transaction.status = PaymentStatus.SUCCESS if data.success else PaymentStatus.FAILED
    await session.commit()

    store = await session.scalar(
        select(MerchantStore).where(MerchantStore.id == transaction.store_id)
    )
    if store and store.webhook_url:
        background_tasks.add_task(
            send_webhook,
            store.webhook_url,
            store.api_key,
            {
                "event": "payment.status_changed",
                "transaction_id": str(transaction.id),
                "order_id": transaction.order_id,
                "status": transaction.status.value,
                "amount": transaction.amount,
                "currency": transaction.currency,
            },
        )

    return transaction
