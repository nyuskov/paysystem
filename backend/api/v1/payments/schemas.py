import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from models.payment import PaymentStatus


class MerchantStoreInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    website_url: HttpUrl = Field(max_length=255)
    webhook_url: HttpUrl | None = Field(default=None, max_length=255)


class MerchantStoreOutput(BaseModel):
    # from_attributes нужен, чтобы читать поля прямо с ORM-объекта MerchantStore
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str = Field(min_length=1, max_length=100)
    website_url: HttpUrl = Field(max_length=255)
    webhook_url: HttpUrl | None = Field(default=None, max_length=255)


class TransactionOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    amount: float
    currency: str = Field(min_length=3, max_length=3)
    description: str | None = Field(default=None, max_length=255)
    order_id: str = Field(min_length=1, max_length=100)
    status: PaymentStatus
    created_at: datetime
    store_id: uuid.UUID
    return_url: HttpUrl | None = None


class TransactionInput(BaseModel):
    amount: float = Field(gt=0)
    currency: Literal["RUB", "USD", "EUR"] = "RUB"
    order_id: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    return_url: HttpUrl | None = Field(default=None, max_length=255)


class TransactionPayInput(BaseModel):
    success: bool = True


class TransactionCreated(TransactionOutput):
    # Ссылка на страницу оплаты (фронт шлюза)
    payment_url: str
