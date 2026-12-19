"""Хелперы для интеграционных тестов API."""

DEFAULT_EMAIL = "merchant@test.ru"
DEFAULT_PASSWORD = "secret12345"
DEFAULT_WEBSITE = "https://shop.example.com"


async def register_and_login(
    client,
    email: str = DEFAULT_EMAIL,
    password: str = DEFAULT_PASSWORD,
) -> str:
    register = await client.post(
        "/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "company_name": "Test Company",
        },
    )
    assert register.status_code == 201, register.text

    login = await client.post(
        "/v1/auth/jwt/login",
        data={"username": email, "password": password},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


async def create_store(
    client,
    token: str,
    name: str = "Test Store",
    website_url: str = DEFAULT_WEBSITE,
) -> str:
    response = await client.post(
        "/v1/billing/merchants",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": name, "website_url": website_url},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def create_api_key(
    client,
    token: str,
    store_id: str,
    *,
    name: str = "test",
    livemode: bool = True,
) -> dict:
    response = await client.post(
        f"/v1/billing/merchants/{store_id}/api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": name, "livemode": livemode},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def setup_store_and_key(client, token: str) -> tuple[str, str]:
    store_id = await create_store(client, token)
    key = await create_api_key(client, token, store_id)
    return store_id, key["api_key"]


async def create_payment(
    client,
    api_key: str,
    *,
    amount_minor: int = 100000,
    currency: str = "RUB",
    order_id: str = "order-1",
    order_key: str | None = None,
    return_url: str | None = f"{DEFAULT_WEBSITE}/thanks",
    description: str | None = "Test order",
) -> dict:
    headers = {"X-API-Key": api_key}
    if order_key is not None:
        headers["Idempotency-Key"] = order_key
    payload: dict = {
        "amount_minor": amount_minor,
        "currency": currency,
        "order_id": order_id,
    }
    if return_url is not None:
        payload["return_url"] = return_url
    if description is not None:
        payload["description"] = description
    response = await client.post("/v1/payments", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def pay_successfully(client, payment_id: str) -> dict:
    response = await client.post(
        f"/v1/checkout/{payment_id}/simulate", json={"success": True}
    )
    assert response.status_code == 200, response.text
    return response.json()
