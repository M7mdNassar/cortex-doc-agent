from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("Starting up application...")

    # 1. Warm up ML models
    try:
        from src.infrastructure.embeddings.model_loader import embedding_loader
        from src.infrastructure.rerankers.model_loader import reranker_loader

        embedding_loader.load()
        reranker_loader.load()
        logger.info("ML models loaded successfully.")
    except ImportError:
        logger.warning(
            "PyTorch/sentence-transformers not found. Skipping model warmup. "
            "(Expected when running locally on Intel Mac without Docker.)"
        )
    except Exception as e:
        logger.error(f"Error loading ML models: {e}")

    # 2. Warm up sparse BM25 model (used by retriever on every /chat call)
    try:
        from src.application.agents.retriever.retriever_agent import (
            _get_sparse_model,
        )

        _get_sparse_model()
        logger.info("Sparse BM25 model warmed.")
    except Exception as e:
        logger.warning(f"Sparse BM25 warmup failed: {e}")

    # 3. Initialize Qdrant (use the cached singleton, not a throwaway client)
    try:
        from src.api.dependencies.providers import get_vector_store
        from src.infrastructure.vector_store.collections import (
            init_qdrant_collections,
        )

        qdrant = get_vector_store()
        await init_qdrant_collections(qdrant.client)
        logger.info("Qdrant collections initialized.")
    except Exception as e:
        logger.error(f"Failed to initialize Qdrant during startup: {e}")

    logger.info("Application startup complete.")

    yield

    # ---------- Shutdown ----------
    logger.info("Shutting down application...")

    try:
        from src.infrastructure.relational.db import engine

        await engine.dispose()
        logger.info("Database engine disposed.")
    except Exception as e:
        logger.warning(f"Database cleanup failed: {e}")

    try:
        from src.infrastructure.cache.redis_client import redis_pool

        await redis_pool.disconnect()
        logger.info("Redis connection pool closed.")
    except Exception as e:
        logger.warning(f"Redis cleanup failed: {e}")

    try:
        from src.api.dependencies.providers import get_vector_store

        if get_vector_store.cache_info().currsize > 0:
            qdrant = get_vector_store()
            await qdrant.client.close()
            logger.info("Qdrant client closed.")
    except Exception as e:
        logger.warning(f"Qdrant cleanup failed: {e}")

    logger.info("Shutdown complete.")
