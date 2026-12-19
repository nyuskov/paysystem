import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class MerchantStoreInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    website_url: HttpUrl = Field(max_length=255)


class MerchantStoreUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    website_url: HttpUrl | None = Field(default=None, max_length=255)


class MerchantStoreOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str = Field(min_length=1, max_length=100)
    website_url: HttpUrl = Field(max_length=255)
    created_at: datetime


class ApiKeyInput(BaseModel):
    name: str = Field(default="default", min_length=1, max_length=100)
    livemode: bool = True


class ApiKeyOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    key_prefix: str
    livemode: bool
    created_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None


class ApiKeyCreated(ApiKeyOutput):
    # Полный ключ возвращается один раз при создании
    api_key: str


class WebhookEndpointInput(BaseModel):
    url: HttpUrl = Field(max_length=255)


class WebhookEndpointUpdate(BaseModel):
    enabled: bool


class WebhookEndpointOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: HttpUrl
    secret: str
    enabled: bool
    created_at: datetime
