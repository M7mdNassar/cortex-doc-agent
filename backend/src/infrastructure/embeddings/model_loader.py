from typing import ClassVar, Self

import structlog
from fastembed import TextEmbedding

from src.core.config import settings

logger = structlog.get_logger(__name__)


class EmbeddingModelLoader:
    """Process-wide singleton for the dense embedding model.

    Pulls the model name from ``settings.EMBEDDING_MODEL`` (previously
    hard-coded in ``bge_adapter.py``, causing drift with the vector-store
    dimension config — M9). Uses fastembed's ONNX backend so the worker
    does not need PyTorch.
    """

    _instance: ClassVar[Self | None] = None
    _model: TextEmbedding | None = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load(self) -> TextEmbedding:
        if self._model is None:
            logger.info(f"Loading FastEmbed embedding model: {settings.EMBEDDING_MODEL}")
            self._model = TextEmbedding(model_name=settings.EMBEDDING_MODEL)
            logger.info("FastEmbed model loaded successfully.")
        return self._model


embedding_loader = EmbeddingModelLoader()
