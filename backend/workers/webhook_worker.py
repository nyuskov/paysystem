"""Фоновый воркер outbox-доставки вебхуков.

Запускается из lifespan FastAPI. Для нескольких инстансов приложения
лучше вынести в отдельный процесс/контейнер (тот же цикл в __main__).
"""

import asyncio
import logging

from core.config import settings
from models.user import async_session_maker
from services.webhooks import process_pending_deliveries

logger = logging.getLogger("paysystem.webhooks")


async def webhook_worker_loop(stop_event: asyncio.Event) -> None:
    logger.info("Webhook worker started")
    while not stop_event.is_set():
        try:
            async with async_session_maker() as session:
                delivered = await process_pending_deliveries(session)
                if delivered:
                    logger.info("Delivered %s webhook(s)", delivered)
        except Exception:
            logger.exception("Webhook worker iteration failed")
        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=settings.webhook_poll_interval_seconds,
            )
        except asyncio.TimeoutError:
            continue
    logger.info("Webhook worker stopped")


async def _main() -> None:
    stop_event = asyncio.Event()
    try:
        await webhook_worker_loop(stop_event)
    except (KeyboardInterrupt, asyncio.CancelledError):
        stop_event.set()


if __name__ == "__main__":
    asyncio.run(_main())
