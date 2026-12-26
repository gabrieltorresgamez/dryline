.PHONY: install check check-backend check-frontend format

install:
	cd backend && uv sync --locked
	cd frontend && npm ci

check: check-backend check-frontend

check-backend:
	cd backend && uv run --locked ruff format --check . && uv run --locked ruff check . \
		&& uv run --locked mypy && uv run --locked pytest -q

check-frontend:
	cd frontend && npm run check && npm run build

format:
	cd backend && uv run ruff format . && uv run ruff check --fix .
	cd frontend && npm run format
