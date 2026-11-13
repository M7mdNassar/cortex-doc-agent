FROM python:3.12-slim AS base

# curl is required only for the compose healthcheck on this service.
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uv/bin/

ENV PATH="/uv/bin:/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# -----------------
# Development Stage
# -----------------
FROM base AS development
COPY backend/pyproject.toml backend/uv.lock* /app/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --all-extras
COPY backend/ /app/

# -----------------
# Production Stage
# -----------------
FROM base AS production
COPY backend/pyproject.toml backend/uv.lock* /app/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --no-dev
COPY backend/ /app/

RUN mkdir -p /app/data/uploads

EXPOSE 8000
# --workers 1 : deliberate — ML models are loaded per-process.
# --loop uvloop --http httptools : uvicorn[standard] high-perf backend.
# --no-access-log : structlog already logs every request.
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--loop", "uvloop", "--http", "httptools", "--no-access-log"]