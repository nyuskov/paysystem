"""Утилиты для API-ключей, подписей вебхуков и HMAC-проверок."""

import hashlib
import hmac
import secrets
import time

API_KEY_PREFIX_LIVE = "sk_live_"
API_KEY_PREFIX_TEST = "sk_test_"


def hash_api_key(key: str) -> str:
    # Ключ имеет высокую энтропию (>= 256 бит), поэтому достаточно SHA-256
    return hashlib.sha256(key.encode()).hexdigest()


def generate_api_key(livemode: bool = True) -> tuple[str, str, str]:
    """Возвращает (полный ключ, префикс для поиска/UI, хэш для БД)."""
    prefix = API_KEY_PREFIX_LIVE if livemode else API_KEY_PREFIX_TEST
    full_key = prefix + secrets.token_urlsafe(32)
    return full_key, full_key[:16], hash_api_key(full_key)


def generate_webhook_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def sign_webhook_payload(secret: str, timestamp: int, body: bytes) -> str:
    """Подпись вебхука мерчанту: t=<unix>,v1=<hex hmac(secret, 't.body')>."""
    message = f"{timestamp}.".encode() + body
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify_webhook_signature(
    secret: str,
    header_value: str,
    body: bytes,
    tolerance_seconds: int = 300,
) -> bool:
    """Проверка подписи вебхука (для приёмников/тестов, в т.ч. реплей-защита)."""
    try:
        parts = dict(item.split("=", 1) for item in header_value.split(","))
        timestamp = int(parts["t"])
        signature = parts["v1"]
    except (ValueError, KeyError, AttributeError):
        return False

    if abs(int(time.time()) - timestamp) > tolerance_seconds:
        return False

    message = f"{timestamp}.".encode() + body
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_hmac_sha256(secret: str, body: bytes, signature: str) -> bool:
    """Проверка простого заголовка вида `sha256=<hex>` или `<hex>`."""
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    provided = signature.removeprefix("sha256=")
    return hmac.compare_digest(expected, provided)


def hmac_sha256_hex(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
