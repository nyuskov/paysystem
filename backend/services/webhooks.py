"""Outbox-доставка вебхуков мерчантам: запись в БД + воркер с ретраями."""

import json
import time
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.config import settings
from core.security import sign_webhook_payload
from models.payment import (
    WebhookDelivery,
    WebhookDeliveryStatus,
    WebhookEndpoint,
    utcnow,
)


async def enqueue_event(
    session: AsyncSession,
    store_id: uuid.UUID,
    event_type: str,
    data: dict,
) -> list[WebhookDelivery]:
    """Создаёт доставки для всех включённых вебхук-эндпоинтов магазина."""
    endpoints = (
        await session.scalars(
            select(WebhookEndpoint).where(
                WebhookEndpoint.store_id == store_id,
                WebhookEndpoint.enabled.is_(True),
            )
        )
    ).all()
    event_id = uuid.uuid4()
    created_at = int(time.time())
    deliveries: list[WebhookDelivery] = []
    for endpoint in endpoints:
        payload = {
            "id": str(event_id),
            "type": event_type,
            "created": created_at,
            "data": data,
        }
        delivery = WebhookDelivery(
            endpoint_id=endpoint.id,
            event_id=event_id,
            event_type=event_type,
            payload=payload,
        )
        session.add(delivery)
        deliveries.append(delivery)
    await session.flush()
    return deliveries


def retry_delay(attempts: int) -> timedelta:
    base = max(settings.webhook_retry_base_seconds, 1)
    return timedelta(seconds=base * (2 ** max(attempts - 1, 0)))


async def process_pending_deliveries(session: AsyncSession) -> int:
    """Отправляет созревшие доставки. Возвращает число успешных."""
    now = utcnow()
    due = (
        await session.scalars(
            select(WebhookDelivery)
            .options(selectinload(WebhookDelivery.endpoint))
            .where(
                WebhookDelivery.status == WebhookDeliveryStatus.PENDING,
                WebhookDelivery.next_attempt_at <= now,
            )
            .order_by(WebhookDelivery.next_attempt_at)
            .limit(50)
        )
    ).all()
    if not due:
        return 0

    delivered = 0
    timeout = settings.webhook_timeout_seconds
    async with httpx.AsyncClient(timeout=timeout) as client:
        for delivery in due:
            endpoint = delivery.endpoint
            if endpoint is None or not endpoint.enabled:
                delivery.status = WebhookDeliveryStatus.FAILED
                delivery.last_error = "Endpoint disabled or deleted"
                await session.commit()
                continue

            body = json.dumps(
                delivery.payload, separators=(",", ":"), default=str
            ).encode()
            timestamp = int(time.time())
            headers = {
                "Content-Type": "application/json",
                "X-Webhook-Id": str(delivery.event_id),
                "X-Webhook-Event": delivery.event_type,
                "X-Webhook-Timestamp": str(timestamp),
                "X-Webhook-Signature": sign_webhook_payload(
                    endpoint.secret, timestamp, body
                ),
            }

            delivery.attempts += 1
            try:
                response = await client.post(
                    endpoint.url, content=body, headers=headers
                )
                delivery.last_response_code = response.status_code
                if 200 <= response.status_code < 300:
                    delivery.status = WebhookDeliveryStatus.DELIVERED
                    delivery.delivered_at = utcnow()
                    delivery.last_error = None
                    delivered += 1
                else:
                    delivery.last_error = (
                        f"HTTP {response.status_code}: {response.text[:200]}"
                    )
                    _schedule_retry_or_fail(delivery)
            except httpx.HTTPError as exc:
                delivery.last_error = f"{type(exc).__name__}: {exc}"
                _schedule_retry_or_fail(delivery)
            await session.commit()

    return delivered


def _schedule_retry_or_fail(delivery: WebhookDelivery) -> None:
    if delivery.attempts >= settings.webhook_max_attempts:
        delivery.status = WebhookDeliveryStatus.FAILED
    else:
        delivery.next_attempt_at = utcnow() + retry_delay(delivery.attempts)
