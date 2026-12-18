from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, SecretStr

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
    cors_origins: list[str] = ["http://localhost"]

    @property
    def jwt_secret_value(self) -> str:
        return self.jwt_secret.get_secret_value()


settings = Settings()
