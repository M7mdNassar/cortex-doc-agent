import asyncio
from typing import TypedDict

from fastapi import APIRouter
from sqlalchemy import text
from starlette.responses import Response

from src.infrastructure.cache.redis_client import get_redis_client
from src.infrastructure.relational.db import engine

router = APIRouter()

# Per-dependency timeout. Prevents a single slow dependency from stalling
# the entire health check (and the healthcheck Docker uses to gate startup).
_TIMEOUT_S = 2.0


class HealthResponse(TypedDict):
    status: str
    dependencies: dict[str, str]


@router.get("/healthz")
async def liveness() -> dict[str, str]:
    """Liveness probe — always 200 if the process is running.
    Used by docker-compose healthcheck. Never checks dependencies."""
    return {"status": "alive"}


@router.get("/health")
async def readiness(response: Response) -> HealthResponse:
    """Readiness probe — checks each dependency.

    Returns 200 when everything is ok, 503 when any dependency is down.
    The frontend reads the body to distinguish 'ok' from 'degraded'.
    """
    status: HealthResponse = {"status": "ok", "dependencies": {}}

    # SQLite
    try:
        async with asyncio.timeout(_TIMEOUT_S):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        status["dependencies"]["sqlite"] = "ok"
    except Exception:
        status["dependencies"]["sqlite"] = "down"
        status["status"] = "degraded"

    # Qdrant — use the singleton from providers (do NOT construct a new client).
    try:
        from src.api.dependencies.providers import get_vector_store

        client = get_vector_store().client
        async with asyncio.timeout(_TIMEOUT_S):
            await client.get_collections()
        status["dependencies"]["qdrant"] = "ok"
    except Exception:
        status["dependencies"]["qdrant"] = "down"
        status["status"] = "degraded"

    # Redis — the pool is already a singleton in redis_client.
    try:
        redis = get_redis_client()
        async with asyncio.timeout(_TIMEOUT_S):
            await redis.ping()
        status["dependencies"]["redis"] = "ok"
    except Exception:
        status["dependencies"]["redis"] = "down"
        status["status"] = "degraded"

    if status["status"] == "degraded":
        response.status_code = 503

    return status
