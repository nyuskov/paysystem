from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/.env — путь относительно этого файла, а не cwd
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    jwt_secret: SecretStr = Field(min_length=32)
    reset_password_secret: SecretStr = Field(min_length=32)
    verification_token_secret: SecretStr = Field(min_length=32)
    database_url: SecretStr

    jwt_lifetime_seconds: int = 3600
    debug: bool = False
    # SQL echo (каждый запрос в лог) — только когда нужен разбор SQL
    sql_echo: bool = False
    cors_origins: list[str] = ["http://localhost"]

    # --- Платёжный провайдер (эквайринг) ---
    # Сейчас реализован "fake" — эмуляция для dev. Боевой провайдер
    # подключается через services/providers.py с тем же интерфейсом.
    provider: str = "fake"
    provider_webhook_secret: SecretStr = Field(min_length=32)
    # Базовый адрес фронтенда шлюза (для checkout_url)
    app_base_url: str = "http://localhost"

    # Комиссия шлюза в базисных пунктах (250 = 2.5%)
    platform_fee_bps: int = Field(default=250, ge=0, le=5000)

    # --- Вебхуки мерчантам (outbox-воркер) ---
    enable_webhook_worker: bool = True
    webhook_poll_interval_seconds: float = 2.0
    webhook_timeout_seconds: float = 5.0
    webhook_max_attempts: int = 8
    webhook_retry_base_seconds: int = 60
    webhook_signature_tolerance_seconds: int = 300

    @property
    def jwt_secret_value(self) -> str:
        return self.jwt_secret.get_secret_value()


settings = Settings()
