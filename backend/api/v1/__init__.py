from fastapi import APIRouter

from api.v1.home import router as home_router
from api.v1.payments.checkout import router as checkout_router
from api.v1.payments.dashboard import router as billing_payments_router
from api.v1.payments.views import router as merchant_router
from api.v1.stores.views import router as stores_router
from core.user import auth_backend, fastapi_users_inc
from schemas.user import UserCreate, UserRead, UserUpdate

router = APIRouter()

router.include_router(home_router, prefix="/home", tags=["Home"])

router.include_router(
    fastapi_users_inc.get_auth_router(auth_backend), prefix="/auth/jwt", tags=["Auth"]
)

# Регистрация -> /v1/auth/register
router.include_router(
    fastapi_users_inc.get_register_router(UserRead, UserCreate),
    prefix="/auth",
    tags=["Auth"],
)

# Профиль мерчанта -> /v1/users/me
router.include_router(
    fastapi_users_inc.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["Users"],
)

# Кабинет мерчанта (JWT): магазины, ключи, вебхуки, транзакции
router.include_router(stores_router, prefix="/billing", tags=["Billing"])
router.include_router(billing_payments_router, prefix="/billing", tags=["Billing"])

# Публичное API мерчанта (API-ключ): платежи, возвраты, баланс
router.include_router(merchant_router, tags=["Payments"])

# Страница оплаты и колбэки платёжного провайдера
router.include_router(checkout_router, tags=["Checkout"])
