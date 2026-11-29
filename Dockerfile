# syntax=docker/dockerfile:1.7
#
# Um serviço só: o FastAPI serve a API (/api/v1) e o React compilado.
#   docker build -t lavajato .            -> imagem de produção (último estágio)
#   docker compose up                     -> desenvolvimento (usa o estágio api-dev)

ARG PYTHON_VERSION=3.14
ARG NODE_VERSION=24
ARG UV_VERSION=0.13.7

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ---------------------------------------------------------------------------
# 1) Front: Node compila o React (Vite) para /front/dist
# ---------------------------------------------------------------------------
FROM node:${NODE_VERSION}-slim AS front
WORKDIR /front
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# 2) Desenvolvimento da API (docker-compose): todas as dependências e --reload
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS api-dev
COPY --from=uv /uv /uvx /bin/
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# ---------------------------------------------------------------------------
# 3) Produção: Python slim + dependências travadas (uv.lock) + build do React
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS producao
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project \
    && rm /bin/uv

COPY backend/app ./app
# Textos do bot (seção 13), validados na subida: arquivo errado impede a API de subir.
COPY config ./config
COPY --from=front /front/dist ./static

# Usuário sem privilégios. /app/data só serve ao SQLite local; em produção o banco é o Turso.
RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app/data \
    && chown app:app /app/data
USER app

ENV AMBIENTE=producao \
    FRONTEND_DIST=/app/static     MENSAGENS_BOT=/app/config/mensagens-bot.json \
    PORT=8000
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/v1/health', timeout=4)"

# 1 worker: o hub de tempo real (SSE) vive em memória, num processo só.
# --timeout-graceful-shutdown 5: conexões SSE abertas não seguram o deploy.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-graceful-shutdown 5 --proxy-headers --forwarded-allow-ips='*'"]
