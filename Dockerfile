# ai: claude-sonnet-5-5 | 2026-12-20
# Base images are pinned by digest (see INFRASTRUCTURE_STANDARDS provenance). To update:
# `docker buildx imagetools inspect <tag> --format '{{.Manifest.Digest}}'`, then smoke-test.
# Production image: FastAPI serving the built React frontend on :8765.
# Build context is the repo root (it needs both frontend/ and backend/).

# ── Stage 1: build the frontend ───────────────────────────────────────────────
FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76 AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.11.6@sha256:b1e699368d24c57cda93c338a57a8c5a119009ba809305cc8e86986d4a006754 /uv /usr/local/bin/uv

# UV_LINK_MODE=copy: pyproject sets link-mode=symlink for local dev, which would leave
# dangling links in the venv once the build cache is gone. Copy real files instead.
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app/backend

# Dependencies first so this layer is cached until pyproject.toml / uv.lock change.
# --frozen, not --locked: --locked would need the sibling ../infra repo (zt-common,
# a dev-only dependency) to validate the lockfile. deploy.ps1 runs `uv lock --check`
# on the dev machine, where ../infra exists, before every build.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/app ./app
# app/main.py serves ../../frontend/dist relative to itself.
COPY --from=frontend /app/frontend/dist /app/frontend/dist

# SQLite lives on a mounted volume so it survives image rebuilds.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown app /data
USER app

ENV PATH="/app/backend/.venv/bin:$PATH" \
    SQLITE_DATABASE_URL="sqlite:////data/costco_prices.db"
VOLUME /data
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)"]

# Migrate, then serve. exec so uvicorn is PID 1 and receives SIGTERM from `docker stop`.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8765"]
