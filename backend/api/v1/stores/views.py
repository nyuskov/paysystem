import ipaddress
import socket
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import HttpUrl
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from api.v1.payments.deps import get_owned_store
from api.v1.payments.schemas import BalanceOutput
from api.v1.stores.schemas import (
    ApiKeyCreated,
    ApiKeyInput,
    ApiKeyOutput,
    MerchantStoreInput,
    MerchantStoreOutput,
    MerchantStoreUpdate,
    WebhookEndpointInput,
    WebhookEndpointOutput,
    WebhookEndpointUpdate,
)
from core.config import settings
from core.security import generate_webhook_secret
from core.user import current_active_user
from models.payment import (
    ApiKey,
    MerchantStore,
    WebhookEndpoint,
)
from models.user import User, get_async_session
from services import api_keys as api_keys_service
from services import ledger as ledger_service

router = APIRouter()


def _validate_webhook_url(url: HttpUrl) -> None:
    """SSRF-защита: не шлём вебхуки на внутренние адреса (кроме DEBUG)."""
    parsed = urlparse(str(url))
    host = parsed.hostname
    if not host:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid webhook URL")
    if settings.debug:
        return
    try:
        addresses = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Cannot resolve webhook host"
        ) from exc
    for info in addresses:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Webhook URL must point to a public host",
            )


@router.get("/merchants", response_model=list[MerchantStoreOutput])
async def get_merchants(
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user),
):
    query = (
        select(MerchantStore)
        .where(MerchantStore.owner_id == user.id)
        .order_by(MerchantStore.created_at.desc())
    )
    return list((await session.scalars(query)).all())


@router.post(
    "/merchants",
    response_model=MerchantStoreOutput,
    status_code=status.HTTP_201_CREATED,
)
async def create_merchant(
    data: MerchantStoreInput,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(current_active_user),
):
    store = MerchantStore(
        name=data.name,
        website_url=str(data.website_url),
        owner_id=user.id,
    )
    session.add(store)
    await session.commit()
    await session.refresh(store)
    return store


@router.get("/merchants/{store_id}", response_model=MerchantStoreOutput)
async def get_merchant(
    store: MerchantStore = Depends(get_owned_store),
):
    return store


@router.patch("/merchants/{store_id}", response_model=MerchantStoreOutput)
async def update_merchant(
    data: MerchantStoreUpdate,
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    if data.name is not None:
        store.name = data.name
    if data.website_url is not None:
        store.website_url = str(data.website_url)
    await session.commit()
    return store


@router.delete("/merchants/{store_id}")
async def delete_merchant(
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    try:
        await session.execute(delete(MerchantStore).where(MerchantStore.id == store.id))
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Store has payments and cannot be deleted",
        ) from exc
    return {"deleted": True}


# --- API-ключи ---


@router.get("/merchants/{store_id}/api-keys", response_model=list[ApiKeyOutput])
async def list_api_keys(
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    query = (
        select(ApiKey)
        .where(ApiKey.store_id == store.id)
        .order_by(ApiKey.created_at.desc())
    )
    return list((await session.scalars(query)).all())


@router.post(
    "/merchants/{store_id}/api-keys",
    response_model=ApiKeyCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_api_key_endpoint(
    data: ApiKeyInput,
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    api_key, full_key = await api_keys_service.create_api_key(
        session,
        store.id,
        name=data.name,
        livemode=data.livemode,
    )
    await session.commit()
    return ApiKeyCreated(
        **ApiKeyOutput.model_validate(api_key).model_dump(),
        api_key=full_key,
    )


@router.delete("/merchants/{store_id}/api-keys/{key_id}", response_model=ApiKeyOutput)
async def revoke_api_key(
    key_id: uuid.UUID,
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    api_key = await session.scalar(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.store_id == store.id)
    )
    if api_key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API key not found")
    if api_key.revoked_at is None:
        api_key.revoked_at = datetime.now(timezone.utc)
        await session.commit()
    return api_key


# --- Вебхук-эндпоинты ---


@router.get(
    "/merchants/{store_id}/webhook-endpoints",
    response_model=list[WebhookEndpointOutput],
)
async def list_webhook_endpoints(
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    query = (
        select(WebhookEndpoint)
        .where(WebhookEndpoint.store_id == store.id)
        .order_by(WebhookEndpoint.created_at.desc())
    )
    return list((await session.scalars(query)).all())


@router.post(
    "/merchants/{store_id}/webhook-endpoints",
    response_model=WebhookEndpointOutput,
    status_code=status.HTTP_201_CREATED,
)
async def create_webhook_endpoint(
    data: WebhookEndpointInput,
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    _validate_webhook_url(data.url)
    endpoint = WebhookEndpoint(
        store_id=store.id,
        url=str(data.url),
        secret=generate_webhook_secret(),
    )
    session.add(endpoint)
    await session.commit()
    await session.refresh(endpoint)
    return endpoint


@router.patch(
    "/merchants/{store_id}/webhook-endpoints/{endpoint_id}",
    response_model=WebhookEndpointOutput,
)
async def update_webhook_endpoint(
    endpoint_id: uuid.UUID,
    data: WebhookEndpointUpdate,
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    endpoint = await session.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == endpoint_id,
            WebhookEndpoint.store_id == store.id,
        )
    )
    if endpoint is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Webhook endpoint not found")
    endpoint.enabled = data.enabled
    await session.commit()
    return endpoint


@router.delete("/merchants/{store_id}/webhook-endpoints/{endpoint_id}")
async def delete_webhook_endpoint(
    endpoint_id: uuid.UUID,
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    endpoint = await session.scalar(
        select(WebhookEndpoint).where(
            WebhookEndpoint.id == endpoint_id,
            WebhookEndpoint.store_id == store.id,
        )
    )
    if endpoint is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Webhook endpoint not found")
    await session.delete(endpoint)
    await session.commit()
    return {"deleted": True}


@router.get("/merchants/{store_id}/balance", response_model=BalanceOutput)
async def get_store_balance(
    store: MerchantStore = Depends(get_owned_store),
    session: AsyncSession = Depends(get_async_session),
):
    balances = await ledger_service.get_balances(session, store.id)
    return BalanceOutput(store_id=store.id, balances=balances)
