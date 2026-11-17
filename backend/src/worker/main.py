import asyncio

import structlog
from celery.signals import worker_process_init

from src.infrastructure.queue.celery_app import celery_app
from src.infrastructure.vector_store.collections import init_qdrant_collections
from src.infrastructure.vector_store.qdrant_adapter import QdrantAdapter

logger = structlog.get_logger(__name__)

# Celery entrypoint referenced by infrastructure/docker/worker.Dockerfile
# (CMD ["celery", "-A", "src.worker.main", ...]).
celery = celery_app


@worker_process_init.connect  # type: ignore[untyped-decorator]
def _ensure_qdrant_collection(sender: object, **_kwargs: object) -> None:
    """Ensure the Qdrant collection exists before this worker child starts.

    Uses ``worker_process_init`` (fires per child, *before* task consumption)
    rather than ``worker_ready`` (fires once in the master, *after* children
    start — leaving a race window where a task could hit a missing collection).

    ``init_qdrant_collections`` is idempotent: it short-circuits if the
    collection already exists, so running this per child is safe and cheap.
    """

    async def _init() -> None:
        adapter = QdrantAdapter()
        try:
            await init_qdrant_collections(adapter.client)
        finally:
            await adapter.client.close()

    try:
        asyncio.run(_init())
        logger.info("Qdrant collection ensured on worker child init")
    except Exception as e:
        # Do NOT crash the worker: tasks will fail with collection-not-found
        # and their jobs will be marked FAILED (C1). The operator can fix the
        # Qdrant URL / restart the worker without a cascading failure.
        logger.error(f"Failed to ensure Qdrant collection at worker startup: {e}")
