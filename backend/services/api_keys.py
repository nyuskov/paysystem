import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.security import generate_api_key, hash_api_key
from models.payment import ApiKey


async def create_api_key(
    session: AsyncSession,
    store_id: uuid.UUID,
    name: str = "default",
    livemode: bool = True,
) -> tuple[ApiKey, str]:
    """Создаёт ключ, возвращает (ORM-запись, полный ключ — показать один раз)."""
    full_key, key_prefix, key_hash = generate_api_key(livemode)
    api_key = ApiKey(
        store_id=store_id,
        name=name,
        key_prefix=key_prefix,
        key_hash=key_hash,
        livemode=livemode,
    )
    session.add(api_key)
    await session.flush()
    return api_key, full_key


async def authenticate_api_key(session: AsyncSession, full_key: str) -> ApiKey | None:
    """Находит действующий ключ по полному значению и обновляет last_used_at."""
    key_hash = hash_api_key(full_key)
    api_key = await session.scalar(
        select(ApiKey).where(
            ApiKey.key_hash == key_hash,
            ApiKey.revoked_at.is_(None),
        )
    )
    if api_key is None:
        return None
    api_key.last_used_at = datetime.now(timezone.utc)
    await session.commit()
    return api_key
