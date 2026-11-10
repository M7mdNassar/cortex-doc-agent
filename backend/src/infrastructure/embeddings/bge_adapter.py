import asyncio

from src.domain.ports.embedder import Embedder

from .model_loader import embedding_loader


class BGEAdapter(Embedder):
    def __init__(self) -> None:
        self.model = embedding_loader.load()

    async def embed_query(self, text: str) -> list[float]:
        # Run CPU-bound PyTorch in a thread to not block the event loop
        embedding = await asyncio.to_thread(self.model.encode, text, normalize_embeddings=True)
        return [float(value) for value in embedding]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        embeddings = await asyncio.to_thread(self.model.encode, texts, normalize_embeddings=True)
        return [[float(value) for value in embedding] for embedding in embeddings]
