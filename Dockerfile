# Paimon's Planner as one container: FastAPI serves the built website and /api.
# Used for cloud hosting (see HOSTING.md, fly.toml). Data lives on a volume at /data.

# --- Build the website ------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- The app ------------------------------------------------------------------------------
FROM python:3.12-slim
# git: genshin.py is pinned to a git commit (see backend/pyproject.toml).
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
COPY data/ /app/data/
COPY extension/ /app/extension/
COPY --from=web /app/frontend/build /app/frontend/build

ENV PP_MODE=hosted \
    PP_DB_PATH=/data/planner.db \
    PP_GAMEDATA_DIR=/data/gamedata \
    PP_DATA_DIR=/app/data \
    PP_FRONTEND_DIR=/app/frontend/build \
    PYTHONUNBUFFERED=1
# PP_SECRET_KEY (encrypts linked-account tokens) must be set as a secret, never baked in.

RUN useradd --create-home planner && mkdir -p /data && chown planner /data
USER planner
EXPOSE 8080
CMD ["uv", "run", "--no-dev", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
