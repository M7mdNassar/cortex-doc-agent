from typing import Protocol

from ..value_objects.sparse_vector import SparseVector


class SparseEmbedder(Protocol):
    async def embed_query(self, text: str) -> SparseVector: ...

    async def embed_documents(self, texts: list[str]) -> list[SparseVector]: ...
