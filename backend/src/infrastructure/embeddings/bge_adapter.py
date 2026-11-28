import asyncio

from src.domain.ports.embedder import Embedder

from .model_loader import embedding_loader


class BGEAdapter(Embedder):
    """Dense embedder backed by fastembed (ONNX).

    Uses the process-wide ``embedding_loader`` singleton so the model is
    loaded exactly once per process (previously there were two competing
    singletons — the loader was dead code — M6).
    """

    def __init__(self) -> None:
        self.model = embedding_loader.load()

    async def embed_query(self, text: str) -> list[float]:
        def _embed() -> list[float]:
            embeddings = list(self.model.embed([text]))
            return [float(v) for v in embeddings[0]]

        return await asyncio.to_thread(_embed)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        def _embed() -> list[list[float]]:
            embeddings = list(self.model.embed(texts))
            return [[float(v) for v in emb] for emb in embeddings]

        return await asyncio.to_thread(_embed)
