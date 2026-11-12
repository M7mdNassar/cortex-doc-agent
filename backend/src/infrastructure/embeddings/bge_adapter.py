import asyncio

from fastembed import TextEmbedding

from src.domain.ports.embedder import Embedder

_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_embedder_instance: TextEmbedding | None = None


def _get_embedder() -> TextEmbedding:
    global _embedder_instance
    if _embedder_instance is None:
        _embedder_instance = TextEmbedding(model_name=_MODEL_NAME)
    return _embedder_instance


class BGEAdapter(Embedder):
    def __init__(self) -> None:
        self.model = _get_embedder()

    async def embed_query(self, text: str) -> list[float]:
        def _embed() -> list[float]:
            embeddings = list(self.model.embed([text]))
            return [float(v) for v in embeddings[0]]

        return await asyncio.to_thread(_embed)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        def _embed() -> list[list[float]]:
            embeddings = list(self.model.embed(texts))
            return [[float(v) for v in emb] for emb in embeddings]

        return await asyncio.to_thread(_embed)
