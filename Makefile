.PHONY: install install-backend install-frontend check check-backend check-frontend format map

install: install-backend install-frontend

install-backend:
	cd backend && uv sync --locked

install-frontend:
	cd frontend && npm ci

check: check-backend check-frontend

check-backend:
	cd backend && uv run --locked ruff format --check . && uv run --locked ruff check . \
		&& uv run --locked mypy && uv run --locked python -m dryline.content ../content \
		&& uv run --locked pytest -q

check-frontend:
	cd frontend && npm run check && npm run build

format:
	cd backend && uv run ruff format . && uv run ruff check --fix .
	cd frontend && npm run format

map:
	cd backend && uv run --locked python -m dryline.mappackage.build --out ../data/map --work ../data/work $(MAP_ARGS)
