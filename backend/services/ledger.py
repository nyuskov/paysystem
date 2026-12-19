import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.payment import LedgerEntry, LedgerEntryType


async def add_entry(
    session: AsyncSession,
    *,
    store_id: uuid.UUID,
    entry_type: LedgerEntryType,
    amount_minor: int,
    currency: str,
    payment_id: uuid.UUID | None = None,
    refund_id: uuid.UUID | None = None,
    description: str | None = None,
) -> LedgerEntry:
    entry = LedgerEntry(
        store_id=store_id,
        payment_id=payment_id,
        refund_id=refund_id,
        entry_type=entry_type,
        amount_minor=amount_minor,
        currency=currency,
        description=description,
    )
    session.add(entry)
    await session.flush()
    return entry


async def get_balances(session: AsyncSession, store_id: uuid.UUID) -> dict[str, int]:
    rows = await session.execute(
        select(
            LedgerEntry.currency,
            func.coalesce(func.sum(LedgerEntry.amount_minor), 0),
        )
        .where(LedgerEntry.store_id == store_id)
        .group_by(LedgerEntry.currency)
    )
    return {currency: int(total) for currency, total in rows.all()}
