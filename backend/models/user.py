from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import String
from fastapi_users.db import SQLAlchemyBaseUserTableUUID
from core.config import settings


class Base(DeclarativeBase):
    pass


# Модель пользователя в PostgreSQL
class User(SQLAlchemyBaseUserTableUUID, Base):
    # Поля id (UUID), email, hashed_password, is_active, is_verified уже включены
    company_name: Mapped[str] = mapped_column(String(length=100), nullable=True)
    balance: Mapped[float] = mapped_column(default=0.0)
    stores = relationship("MerchantStore", back_populates="owner")


# URL подключения к Postgres внутри Docker-сети
# Формат: postgresql+asyncpg://user:password@хост_контейнера:5432/db_name
DATABASE_URL = settings.database_url.get_secret_value()

engine = create_async_engine(DATABASE_URL, echo=True)
async_session_maker = async_sessionmaker(engine, expire_on_commit=False)


async def get_async_session():
    async with async_session_maker() as session:
        yield session
