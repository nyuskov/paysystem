import uuid

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.user import current_active_user
from models.payment import MerchantStore
from models.user import User, get_async_session
from services import api_keys as api_keys_service


async def get_store_by_api_key(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
) -> MerchantStore:
    """Авторизация сервер-сервер по API-ключу (X-API-Key или Bearer)."""
    raw_key = request.headers.get("x-api-key")
    if not raw_key:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            raw_key = auth[7:].strip()
    if not raw_key:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "API key required (X-API-Key or Authorization: Bearer)",
        )

    api_key = await api_keys_service.authenticate_api_key(session, raw_key)
    if api_key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")

    store = await session.get(MerchantStore, api_key.store_id)
    if store is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return store


async def get_owned_store(
    store_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user),
) -> MerchantStore:
    store = await session.scalar(
        select(MerchantStore).where(
            MerchantStore.id == store_id,
            MerchantStore.owner_id == user.id,
        )
    )
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Store not found")
    return store
