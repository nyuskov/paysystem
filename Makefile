PYTEST_ARGS ?=

.PHONY: check backend-lint backend-security backend-test backend-coverage \
        frontend-lint frontend-typecheck frontend-test frontend-coverage

# Полный набор проверок бэкенда и фронтенда
check: backend-lint backend-security backend-test frontend-lint frontend-typecheck frontend-test

backend-lint:
	poetry run ruff check backend

backend-security:
	poetry run bandit -q -c pyproject.toml -r backend
	poetry run pip-audit

# Требует доступной БД (тесты используют отдельную БД <db>_test на том же сервере)
backend-test:
	poetry run pytest $(PYTEST_ARGS)

backend-coverage:
	poetry run pytest --cov-report=html
	@echo "HTML-отчёт: htmlcov/index.html"

frontend-lint:
	docker compose exec -T frontend pnpm lint

frontend-typecheck:
	docker compose exec -T frontend pnpm typecheck

frontend-test:
	docker compose exec -T frontend pnpm test:coverage

frontend-coverage: frontend-test
	@echo "HTML-отчёт: frontend/coverage/index.html"
