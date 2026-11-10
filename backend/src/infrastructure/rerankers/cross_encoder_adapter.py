import asyncio

from src.domain.entities.chunk import Chunk
from src.domain.ports.reranker import Reranker

from .model_loader import reranker_loader


class CrossEncoderAdapter(Reranker):
    def __init__(self) -> None:
        self.model = reranker_loader.load()

    async def rerank(self, query: str, chunks: list[Chunk], top_k: int = 8) -> list[Chunk]:
        if not chunks:
            return []

        pairs = [(query, chunk.text) for chunk in chunks]

        # Run CPU-bound PyTorch in a thread to not block the event loop
        scores = await asyncio.to_thread(self.model.predict, pairs)

        scored_chunks = list(zip(chunks, scores, strict=True))
        scored_chunks.sort(key=lambda x: x[1], reverse=True)

        return [chunk for chunk, score in scored_chunks[:top_k]]
