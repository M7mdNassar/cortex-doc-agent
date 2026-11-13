FROM python:3.12-slim AS base

# No system packages required: parsers are pure Python and this service
# has no healthcheck that needs curl.

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uv/bin/

ENV PATH="/uv/bin:/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

FROM base AS development
COPY backend/pyproject.toml backend/uv.lock* /app/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --all-extras
COPY backend/ /app/

FROM base AS production
COPY backend/pyproject.toml backend/uv.lock* /app/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --no-dev
COPY backend/ /app/

# --concurrency=2           : 2 parallel ingestions, ~1.4 GB peak (fine on dev laptops)
# --max-tasks-per-child=20  : recycle after 20 tasks to bound model-memory creep
CMD ["celery", "-A", "src.worker.main", "worker", "--loglevel=info", "--concurrency=2", "--max-tasks-per-child=20"]