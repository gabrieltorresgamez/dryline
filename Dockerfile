FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/
RUN apt-get update && apt-get install --yes --no-install-recommends git tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-default-groups --no-install-project --no-cache
COPY backend/src src
RUN uv sync --locked --no-dev --no-default-groups --no-editable --no-cache
COPY LICENSE ./
COPY content content
COPY --from=web /web/dist web
RUN useradd --system dryline && install -d -o dryline /data
USER dryline
ENV PATH=/app/.venv/bin:$PATH DATA_DIR=/data WEB_DIR=/app/web PORT=8000 \
    CONTENT_DIR=/app/content CONTENT_REPOSITORY=https://github.com/gabrieltorresgamez/dryline CONTENT_BRANCH=main
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD ["python", "-c", "import os, urllib.request as r; r.build_opener(r.ProxyHandler({})).open(f\"http://127.0.0.1:{os.environ.get('PORT') or 8000}/api/health\", timeout=4)"]
CMD ["python", "-m", "dryline"]
