import asyncio

from src.domain.entities.chunk import Chunk
from src.domain.ports.reranker import Reranker

from .model_loader import reranker_loader


class CrossEncoderAdapter(Reranker):
    def __init__(self) -> None:
        self.model = reranker_loader.load()

    async def rerank(
        self, query: str, chunks: list[Chunk], top_k: int = 8
    ) -> list[tuple[Chunk, float]]:
        if not chunks:
            return []

        pairs = [(query, chunk.text) for chunk in chunks]
        scores = await asyncio.to_thread(self.model.predict, pairs)

        scored = list(zip(chunks, scores, strict=True))
        scored.sort(key=lambda x: float(x[1]), reverse=True)

        return [(chunk, float(score)) for chunk, score in scored[:top_k]]
