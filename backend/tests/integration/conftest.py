import asyncpg
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from tests.conftest import ADMIN_DATABASE_URL, TEST_DB_NAME, pg_dsn


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _test_database():
    """Создаёт отдельную тестовую БД и схему из моделей."""
    admin_conn = await asyncpg.connect(pg_dsn(ADMIN_DATABASE_URL))
    try:
        await admin_conn.execute(
            f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)'
        )
        await admin_conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await admin_conn.close()

    from models import payment as _payment_models  # noqa: F401
    from models.user import Base, engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield

    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _clean_tables(_test_database):
    from models.user import Base, engine

    table_names = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    yield
    async with engine.begin() as conn:
        await conn.execute(
            text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY CASCADE")
        )


@pytest_asyncio.fixture
async def db_session():
    from models.user import async_session_maker

    async with async_session_maker() as session:
        yield session


@pytest_asyncio.fixture
async def client():
    from main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
