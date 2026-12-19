import uuid
import enum
from datetime import datetime, timezone
from sqlalchemy import String, ForeignKey, DateTime, Float, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from models.user import Base


class MerchantStore(Base):
    __tablename__ = "merchant_stores"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(
        String(100)
    )  # Название магазина (например, "My Shoes Shop")
    website_url: Mapped[str] = mapped_column(String(255))
    webhook_url: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Секретный ключ для подписи платежей с сайта мерчанта
    api_key: Mapped[str] = mapped_column(
        String(255), unique=True, default=lambda: f"sk_live_{uuid.uuid4().hex}"
    )

    # Привязка к пользователю из fastapi-users
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE")
    )

    # Отношения (Relationship)
    owner = relationship("User", back_populates="stores")
    payments = relationship("Transaction", back_populates="store")


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"  # Создан, ожидает оплаты
    SUCCESS = "success"  # Успешно оплачен
    FAILED = "failed"  # Отклонен (нет денег / фрод)


class Transaction(Base):
    __tablename__ = "transactions"
    # Идемпотентность: один order_id в рамках магазина — одна транзакция
    __table_args__ = (
        UniqueConstraint("store_id", "order_id", name="uq_transactions_store_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    amount: Mapped[float] = mapped_column(Float)
    # RUB, USD, EUR
    currency: Mapped[str] = mapped_column(String(3), default="RUB")
    status: Mapped[PaymentStatus] = mapped_column(default=PaymentStatus.PENDING)

    # Какую покупку оплачивают (передается от сайта мерчанта)
    order_id: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

    return_url: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # Привязка платежа к конкретному магазину мерчанта
    store_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("merchant_stores.id", ondelete="RESTRICT")
    )
    store = relationship("MerchantStore", back_populates="payments")
