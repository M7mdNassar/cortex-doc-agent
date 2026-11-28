import asyncio

import structlog
from fastembed import SparseTextEmbedding

from src.domain.ports.sparse_embedder import SparseEmbedder
from src.domain.value_objects.sparse_vector import SparseVector

logger = structlog.get_logger(__name__)

_MODEL_NAME = "Qdrant/bm25"
_instance: SparseTextEmbedding | None = None


def _get_model() -> SparseTextEmbedding:
    global _instance
    if _instance is None:
        logger.info(f"Loading sparse model: {_MODEL_NAME}")
        _instance = SparseTextEmbedding(model_name=_MODEL_NAME)
        logger.info("Sparse model loaded.")
    return _instance


class BM25SparseAdapter(SparseEmbedder):
    """Single process-wide BM25 model, offloaded to a thread per call.

    Both the retrieval path and the ingestion pipeline use the same
    process-global model. Calling `.embed()` on the event loop directly
    (as the previous code did) blocks the ASGI loop for every request.
    """

    def __init__(self) -> None:
        self.model = _get_model()

    async def embed_query(self, text: str) -> SparseVector:
        def _embed() -> SparseVector:
            embedding = list(self.model.embed([text]))[0]
            return SparseVector(
                indices=embedding.indices.tolist(),
                values=embedding.values.tolist(),
            )

        return await asyncio.to_thread(_embed)

    async def embed_documents(self, texts: list[str]) -> list[SparseVector]:
        if not texts:
            return []

        def _embed() -> list[SparseVector]:
            return [
                SparseVector(
                    indices=e.indices.tolist(),
                    values=e.values.tolist(),
                )
                for e in self.model.embed(texts)
            ]

        return await asyncio.to_thread(_embed)
