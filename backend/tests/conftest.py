"""Общая настройка окружения для тестов бэкенда.

До импорта приложения задаём DATABASE_URL на отдельную тестовую БД и
безопасные значения настроек, чтобы тесты не трогали рабочую базу и не
зависели от локального backend/.env.
"""

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"


def _load_env_file() -> None:
    if not ENV_PATH.exists():
        return
    for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

# Значения по умолчанию — на случай запуска без backend/.env (CI)
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-" + "a" * 32)
os.environ.setdefault("RESET_PASSWORD_SECRET", "test-reset-secret-" + "b" * 32)
os.environ.setdefault("VERIFICATION_TOKEN_SECRET", "test-verify-secret-" + "c" * 32)
os.environ.setdefault("PROVIDER_WEBHOOK_SECRET", "test-provider-secret-" + "d" * 32)
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://payment_user:secret_payment_pass@db:5432/payment_gate",
)

_base_database_url = os.environ["DATABASE_URL"]
_base_parts = urlsplit(_base_database_url)

ADMIN_DATABASE_URL = urlunsplit(
    (
        _base_parts.scheme,
        _base_parts.netloc,
        "/postgres",
        _base_parts.query,
        _base_parts.fragment,
    )
)

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or urlunsplit(
    (
        _base_parts.scheme,
        _base_parts.netloc,
        "/" + (_base_parts.path.lstrip("/") or "payment_gate") + "_test",
        _base_parts.query,
        _base_parts.fragment,
    )
)

TEST_DB_NAME = urlsplit(TEST_DATABASE_URL).path.lstrip("/")

# Переопределяем окружение после загрузки .env
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["ENABLE_WEBHOOK_WORKER"] = "false"
os.environ["DEBUG"] = "true"
os.environ["SQL_ECHO"] = "false"
os.environ["PROVIDER"] = "fake"
os.environ["PLATFORM_FEE_BPS"] = "250"
os.environ["WEBHOOK_RETRY_BASE_SECONDS"] = "60"
os.environ["WEBHOOK_MAX_ATTEMPTS"] = "3"


def pg_dsn(sqlalchemy_url: str) -> str:
    """Превращает SQLAlchemy URL в DSN для asyncpg.connect."""
    for prefix in ("postgresql+asyncpg://", "postgresql+psycopg://"):
        if sqlalchemy_url.startswith(prefix):
            return "postgresql://" + sqlalchemy_url[len(prefix) :]
    return sqlalchemy_url
