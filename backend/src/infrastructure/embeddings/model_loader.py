from typing import ClassVar, Self

import structlog
from fastembed import TextEmbedding

logger = structlog.get_logger(__name__)


class EmbeddingModelLoader:
    _instance: ClassVar[Self | None] = None
    _model: TextEmbedding | None = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load(self) -> TextEmbedding:
        if self._model is None:
            logger.info("Loading FastEmbed embedding model...")
            self._model = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
            logger.info("FastEmbed model loaded successfully.")
        return self._model


embedding_loader = EmbeddingModelLoader()
