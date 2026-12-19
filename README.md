# paysystem

Платёжный шлюз: мерчанты регистрируются в кабинете, создают магазины и
API-ключи, сайт магазина создаёт платежи, покупатель оплачивает на странице
шлюза, мерчант получает вебхуки с подписью HMAC.

## Стек

- **backend/** — FastAPI, SQLAlchemy async, PostgreSQL, fastapi-users (JWT),
  Alembic-миграции, outbox-воркер вебхуков.
- **frontend/** — Nuxt 4 + Nuxt UI: лендинг, вход/регистрация, кабинет
  (магазины, ключи, вебхуки, платежи), страница оплаты `/pay/:id`.
- **docker-compose.yml** — Traefik (80/443), PostgreSQL, backend, frontend.
  Внешний вход: `/api/**` → backend (префикс `/api` срезается), остальное →
  Nuxt.

## Запуск

```bash
# 1. Настройки и секреты
cp backend/.env.example backend/.env
# заполнить секреты: python -c "import secrets; print(secrets.token_urlsafe(48))"

# 2. Поднять контейнеры
docker compose up -d --build

# 3. Миграции БД (из корня проекта)
docker compose run --rm backend poetry run alembic upgrade head
```

Локально миграции можно запускать и из окружения с зависимостями:
```bash
DATABASE_URL=postgresql+asyncpg://payment_user:<pass>@<host>:5432/payment_gate \
  alembic upgrade head
```

## Конфигурация (`backend/.env`)

| Переменная | Назначение |
|---|---|
| `JWT_SECRET`, `RESET_PASSWORD_SECRET`, `VERIFICATION_TOKEN_SECRET` | секреты JWT и токенов fastapi-users (>= 32 символов) |
| `DATABASE_URL` | строка подключения asyncpg |
| `CORS_ORIGINS` | JSON-список разрешённых origin |
| `DEBUG` | dev-режим: разрешение локальных вебхуков и эмуляции оплаты |
| `SQL_ECHO` | логировать каждый SQL-запрос (по умолчанию `false`, не зависит от `DEBUG`) |
| `PROVIDER` | платёжный провайдер, сейчас `fake` |
| `PROVIDER_WEBHOOK_SECRET` | секрет подписи колбэков провайдера |
| `APP_BASE_URL` | внешний адрес шлюза (для `checkout_url`) |
| `PLATFORM_FEE_BPS` | комиссия шлюза в базисных пунктах (250 = 2.5%) |
| `ENABLE_WEBHOOK_WORKER` | запускать воркер доставки вебхуков в процессе API |
| `WEBHOOK_*` | интервал опроса, таймаут, число попыток, база ретраев |

## Как устроено

### Деньги и статусы
- Суммы — только целые в минорных единицах: `amount_minor` (копейки/центы).
- Статусы платежа: `created → requires_action → authorized → succeeded`,
  а также `failed`, `canceled`, `partially_refunded`, `refunded`.
- Переходы разрешены только по машине состояний
  (`backend/services/payments.py`), каждый переход пишется в `payment_events`.
- Статус меняется **не по кнопке покупателя напрямую**, а через событие
  платёжного провайдера (`POST /api/v1/provider-callbacks/{provider}` с
  проверкой подписи). Для dev есть эмуляция: провайдер `fake` +
  `POST /api/v1/checkout/{id}/simulate` при `DEBUG=true`.

### API-ключи
- Таблица `api_keys`: хранится `key_hash` (SHA-256) и `key_prefix` для UI.
- Полный ключ (`sk_live_...` / `sk_test_...`) показывается один раз при
  создании, затем его можно только отозвать.
- Авторизация публичного API: `X-API-Key: <ключ>` или
  `Authorization: Bearer <ключ>`.

### Вебхуки и баланс
- Outbox: при событии платежа в той же транзакции создаются записи
  `webhook_deliveries` для всех включённых `webhook_endpoints` магазина.
- Воркер (`backend/workers/webhook_worker.py`) отправляет их с ретраями
  (экспоненциальная задержка, `WEBHOOK_MAX_ATTEMPTS`) и подписью
  `X-Webhook-Signature: t=<unix>,v1=<hmac_sha256(secret, "t.body")>`.
- Каждому эндпоинту выдаётся свой секрет `whsec_...` (виден в кабинете).
- Баланс магазина — сумма проводок `ledger_entries` (начисление, комиссия,
  возврат), а не поле «balance».

## Основные эндпоинты (`/api/v1`)

### Кабинет (JWT)
| Метод | Путь | Описание |
|---|---|---|
| `GET/POST` | `/billing/merchants` | список / создание магазинов |
| `GET/PATCH/DELETE` | `/billing/merchants/{id}` | магазин |
| `GET/POST` | `/billing/merchants/{id}/api-keys` | ключи (POST отдаёт полный ключ один раз) |
| `DELETE` | `/billing/merchants/{id}/api-keys/{key_id}` | отзыв ключа |
| `GET/POST` | `/billing/merchants/{id}/webhook-endpoints` | вебхук-эндпоинты |
| `PATCH/DELETE` | `/billing/merchants/{id}/webhook-endpoints/{ep_id}` | вкл/выкл, удаление |
| `GET` | `/billing/merchants/{id}/balance` | баланс магазина |
| `GET` | `/billing/transactions` | платежи магазинов пользователя (`status`, `store_id`, пагинация) |
| `GET` | `/billing/transactions/{id}` | платёж с событиями и возвратами |

### Публичное API мерчанта (API-ключ)
| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/payments` | создать платёж (`Idempotency-Key`, иначе `order:<order_id>`), вернёт `checkout_url` |
| `GET` | `/payments`, `/payments/{id}` | список / статус |
| `POST` | `/payments/{id}/capture` | подтвердить авторизованный платёж |
| `POST` | `/payments/{id}/cancel` | отменить платёж |
| `POST` | `/refunds?payment_id=...` | частичный/полный возврат |
| `GET` | `/refunds`, `/refunds/{id}` | возвраты |
| `GET` | `/balance` | баланс по валютам |

### Страница оплаты и провайдер (без API-ключа)
| Метод | Путь | Описание |
|---|---|---|
| `GET` | `/checkout/{payment_id}` | данные для страницы оплаты |
| `POST` | `/checkout/{payment_id}/simulate` | dev-эмуляция ответа эквайринга (`DEBUG=true`, `PROVIDER=fake`) |
| `POST` | `/provider-callbacks/{provider}` | колбэк эквайринга, заголовок `X-Provider-Signature: sha256=...` |

## Быстрый сценарий через curl

```bash
API=http://localhost/api/v1

# регистрация и вход
curl -X POST $API/auth/register -H "Content-Type: application/json" \
  -d '{"email":"m@test.ru","password":"secret12345","company_name":"Demo"}'
TOKEN=$(curl -s -X POST $API/auth/jwt/login -F "username=m@test.ru" \
  -F "password=secret12345" | jq -r .access_token)

# магазин и ключ
STORE=$(curl -s -X POST $API/billing/merchants \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Demo Shop","website_url":"https://shop.example.com"}')
STORE_ID=$(echo "$STORE" | jq -r .id)
KEY=$(curl -s -X POST $API/billing/merchants/$STORE_ID/api-keys \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"backend"}' | jq -r .api_key)

# платёж
PAY=$(curl -s -X POST $API/payments -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" -H "Idempotency-Key: order-1" \
  -d '{"amount_minor":150000,"currency":"RUB","order_id":"order-1"}')
PAY_ID=$(echo "$PAY" | jq -r .id)
# открыть http://localhost/pay/<id> и нажать «Оплатить» (dev) либо
curl -X POST $API/checkout/$PAY_ID/simulate \
  -H "Content-Type: application/json" -d '{"success":true}'

# статус и баланс
curl $API/payments/$PAY_ID -H "X-API-Key: $KEY"
curl $API/balance -H "X-API-Key: $KEY"
```

## Заметки

- `backend/api/v1/payments/checkout.py` содержит dev-эмуляцию оплаты. При
  подключении боевого эквайринга реализуйте `PaymentProvider` в
  `backend/services/providers.py` и зарегистрируйте его в `_PROVIDERS`;
  эмуляция отключится автоматически при `PROVIDER != fake` или `DEBUG=false`.
- Валидация `webhook_url` запрещает приватные/локальные адреса, кроме
  `DEBUG=true` (защита от SSRF).
- Вебхук-воркер запускается в lifespan API в одном процессе; для нескольких
  реплик запускайте его отдельным процессом:
  `docker compose run -d backend poetry run python -m workers.webhook_worker`
  и выключите `ENABLE_WEBHOOK_WORKER` в API-контейнере.

## Тесты и проверки

### Бэкенд

```bash
poetry install --with dev     # pytest, pytest-asyncio, pytest-cov, ruff, bandit, pip-audit

# тесты (создают и используют отдельную БД <db>_test на том же Postgres)
DATABASE_URL=postgresql+asyncpg://payment_user:<pass>@<host>:5432/payment_gate \
  poetry run pytest

poetry run pytest --cov-report=html   # HTML-отчёт в htmlcov/
poetry run ruff check backend          # линтер: E/F/I/W/B/UP/S/C4 (S — security-правила)
poetry run bandit -q -c pyproject.toml -r backend
poetry run pip-audit                  # аудит зависимостей (advisory)
```

- Покрытие считается `pytest-cov` (`branch = true`), источник —
  `services`, `models`, `api`, `core`, `workers`. Порог **80%** (`fail_under`);
  сейчас ~83%.
- Тесты делятся на `backend/tests/unit` (без БД: криптография/подписи, провайдер,
  машина состояний, воркер) и `backend/tests/integration` (полные HTTP-сценарии
  через ASGI-клиент: магазины, ключи, платежи, возвраты, колбэки, вебхуки).
- Тестовая БД создаётся автоматически из `DATABASE_URL` (имя + `_test`) и
  очищается между тестами; рабочая база не затрагивается.

### Фронтенд

```bash
docker compose exec -T frontend pnpm lint          # ESLint (@nuxt/eslint + tailwind)
docker compose exec -T frontend pnpm typecheck     # nuxt typecheck (vue-tsc)
docker compose exec -T frontend pnpm test:coverage # Vitest + v8 coverage
```

- Покрытие фронтенда: `vitest` + `@vitest/coverage-v8`, порог 80% по
  `app/utils/**`; отчёт в `frontend/coverage/` (HTML + lcov), сейчас 100%.
- Тесты в `frontend/tests/unit/`: форматирование суммы/даты, подписи статусов,
  разбор ошибок API, утилиты `randomInt`/`randomFrom`.

### Makefile и CI

- `make check` — ruff, bandit, pip-audit, pytest, ESLint, typecheck, Vitest.
- `make backend-coverage` / `make frontend-coverage` — HTML-отчёты покрытия.
- `.github/workflows/ci.yml` запускает эти же проверки на push/PR
  (PostgreSQL-сервис для бэкенда; pnpm — для фронтенда). `pip-audit` в CI
  включён в режиме advisory (`continue-on-error`).

