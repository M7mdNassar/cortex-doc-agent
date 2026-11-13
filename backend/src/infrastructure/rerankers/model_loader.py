from typing import ClassVar, Self

import structlog
from fastembed.rerank.cross_encoder import TextCrossEncoder

from src.core.config import settings

logger = structlog.get_logger(__name__)


class RerankerModelLoader:
    """Process-wide singleton for the cross-encoder reranker.

    Uses fastembed's ONNX-backed TextCrossEncoder. This eliminates the
    sentence-transformers + PyTorch dependency (~1.5–2 GB of image weight)
    while keeping the same BAAI/bge-reranker-base model and similar latency.
    """

    _instance: ClassVar[Self | None] = None
    _model: TextCrossEncoder | None = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load(self) -> TextCrossEncoder:
        if self._model is None:
            logger.info(f"Loading reranker model (ONNX): {settings.RERANKER_MODEL}")
            self._model = TextCrossEncoder(model_name=settings.RERANKER_MODEL)
            logger.info("Reranker model loaded successfully.")
        return self._model


reranker_loader = RerankerModelLoader()
