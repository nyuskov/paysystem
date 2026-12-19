import uuid

from fastapi_users import schemas


class UserRead(schemas.BaseUser[uuid.UUID]):
    company_name: str | None = None
    balance: float


class UserCreate(schemas.BaseUserCreate):
    company_name: str | None = None


class UserUpdate(schemas.BaseUserUpdate):
    company_name: str | None = None
