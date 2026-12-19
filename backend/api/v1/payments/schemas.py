import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from models.payment import PaymentStatus, RefundStatus


class PaymentInput(BaseModel):
    # Сумма в минорных единицах (копейки/центы)
    amount_minor: int = Field(gt=0, le=10**12)
    currency: Literal["RUB", "USD", "EUR"] = "RUB"
    order_id: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    return_url: HttpUrl | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] | None = None
    customer_email: str | None = Field(default=None, max_length=255)
    payment_method: str | None = Field(default=None, max_length=50)


class PaymentOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    amount_minor: int
    currency: str = Field(min_length=3, max_length=3)
    status: PaymentStatus
    order_id: str = Field(min_length=1, max_length=100)
    description: str | None = None
    return_url: HttpUrl | None = None
    provider: str
    payment_method: str | None = None
    customer_email: str | None = None
    fee_amount_minor: int
    net_amount_minor: int
    created_at: datetime
    paid_at: datetime | None = None
    authorized_at: datetime | None = None
    canceled_at: datetime | None = None


class PaymentCreated(PaymentOutput):
    checkout_url: str | None = None


class PaymentEventOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    from_status: PaymentStatus | None = None
    to_status: PaymentStatus | None = None
    created_at: datetime


class RefundInput(BaseModel):
    amount_minor: int = Field(gt=0, le=10**12)
    reason: str | None = Field(default=None, max_length=255)


class RefundOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    amount_minor: int
    status: RefundStatus
    provider_refund_id: str | None = None
    reason: str | None = None
    created_at: datetime
    updated_at: datetime


class PaymentDetail(PaymentOutput):
    events: list[PaymentEventOutput] = []
    refunds: list[RefundOutput] = []


class CheckoutOutput(BaseModel):
    payment_id: uuid.UUID
    status: PaymentStatus
    amount_minor: int
    currency: str
    order_id: str
    description: str | None = None
    store_name: str
    return_url: str | None = None
    checkout_url: str | None = None
    can_simulate: bool = False


class CheckoutSimulateInput(BaseModel):
    success: bool = True


class BalanceOutput(BaseModel):
    store_id: uuid.UUID
    balances: dict[str, int]
