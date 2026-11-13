from typing import Any

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.embedder import Embedder
from src.domain.ports.reranker import Reranker
from src.domain.ports.sparse_embedder import SparseEmbedder
from src.domain.ports.vector_store import VectorStore

from .context_selector import ContextSelector


class RetrieverAgent:
    def __init__(
        self,
        embedder: Embedder,
        sparse_embedder: SparseEmbedder,
        vector_store: VectorStore,
        reranker: Reranker,
    ):
        self.embedder = embedder
        self.sparse_embedder = sparse_embedder
        self.vector_store = vector_store
        self.reranker = reranker
        self.context_selector = ContextSelector(max_chunks=8)

    async def retrieve(self, query: str, filters: dict[str, Any] | None = None) -> EvidencePackage:
        dense_vector = await self.embedder.embed_query(query)
        sparse_vector = await self.sparse_embedder.embed_query(query)

        evidence = await self.vector_store.hybrid_search(
            query_dense=dense_vector,
            query_sparse=sparse_vector,
            filters=filters or {},
            limit=40,
        )

        if evidence.is_empty:
            return evidence

        reranked = await self.reranker.rerank(query, evidence.chunks, top_k=15)
        final_chunks = self.context_selector.select(reranked)

        return EvidencePackage(
            chunks=final_chunks,
            tables=evidence.tables,
            diagnostics=evidence.diagnostics,
        )
