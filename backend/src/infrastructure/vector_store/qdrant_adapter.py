from typing import Any

import structlog
from qdrant_client import AsyncQdrantClient, models

from src.core.config import settings
from src.domain.entities.chunk import Chunk
from src.domain.entities.evidence import EvidencePackage
from src.domain.entities.table import Table
from src.domain.exceptions import DomainError
from src.domain.ports.vector_store import VectorStore
from src.domain.value_objects.chunk_id import ChunkId
from src.domain.value_objects.document_id import DocumentId
from src.domain.value_objects.filters import ALLOWED_FILTER_KEYS
from src.domain.value_objects.page_range import PageRange
from src.domain.value_objects.sparse_vector import SparseVector as DomainSparseVector

from .schema import (
    COLLECTION_NAME,
    DENSE_VECTOR_NAME,
    PAYLOAD_ACCESS_TAGS,
    PAYLOAD_CHUNK_ID,
    PAYLOAD_DOC_ID,
    PAYLOAD_DOC_NAME,
    PAYLOAD_PAGE,
    SPARSE_VECTOR_NAME,
)

logger = structlog.get_logger(__name__)


class QdrantAdapter(VectorStore):
    def __init__(self) -> None:
        self.client = AsyncQdrantClient(url=settings.QDRANT_URL)

    async def upsert(
        self,
        chunks: list[Chunk],
        dense_vectors: list[list[float]],
        sparse_vectors: list[DomainSparseVector],
    ) -> None:
        if len(chunks) != len(dense_vectors) or len(chunks) != len(sparse_vectors):
            raise ValueError("Lists must have equal lengths")

        if not chunks:
            return

        points = []
        for chunk, dense, sparse in zip(chunks, dense_vectors, sparse_vectors, strict=True):
            safe_point_id = str(chunk.id).removeprefix("chunk_")

            points.append(
                models.PointStruct(
                    id=safe_point_id,
                    vector={
                        DENSE_VECTOR_NAME: dense,
                        SPARSE_VECTOR_NAME: models.SparseVector(
                            indices=sparse.indices, values=sparse.values
                        ),
                    },
                    payload={
                        PAYLOAD_CHUNK_ID: str(chunk.id),
                        PAYLOAD_DOC_ID: str(chunk.document_id),
                        PAYLOAD_DOC_NAME: chunk.metadata.get("doc_name", "unknown.pdf"),
                        PAYLOAD_PAGE: chunk.page,
                        "section": chunk.section,
                        "text": chunk.text,
                        "parent_id": chunk.parent_id,
                        PAYLOAD_ACCESS_TAGS: chunk.metadata.get("access_tags", []),
                        "is_table": bool(chunk.metadata.get("is_table", False)),
                    },
                )
            )

        await self.client.upsert(collection_name=COLLECTION_NAME, points=points, wait=True)

    def _build_filter(self, filters: dict[str, Any]) -> models.Filter | None:
        if not filters:
            return None

        unknown = set(filters.keys()) - ALLOWED_FILTER_KEYS
        if unknown:
            logger.warning(f"Ignoring unknown filter keys: {sorted(unknown)}")

        must_conditions: list[models.FieldCondition] = []

        if doc_id := filters.get("doc_id"):
            must_conditions.append(
                models.FieldCondition(
                    key=PAYLOAD_DOC_ID,
                    match=models.MatchValue(value=str(doc_id)),
                )
            )

        doc_names = filters.get("doc_names")
        if not doc_names and (doc_name := filters.get("doc_name")):
            doc_names = [doc_name]

        if doc_names:
            must_conditions.append(
                models.FieldCondition(
                    key=PAYLOAD_DOC_NAME,
                    match=models.MatchAny(any=[str(n) for n in doc_names]),
                )
            )

        # Note: `page` (like all ints here) uses `is not None` to distinguish
        # a legitimate 0 from a missing value. Pages are 1-based in practice,
        # so `0` still ends up filtered out by the page >= 1 checks below —
        # but the filter construction itself is honest about what was passed.
        if (page := filters.get("page")) is not None:
            must_conditions.append(
                models.FieldCondition(
                    key=PAYLOAD_PAGE,
                    match=models.MatchValue(value=int(page)),
                )
            )

        if tags := filters.get("access_tags"):
            must_conditions.append(
                models.FieldCondition(
                    key=PAYLOAD_ACCESS_TAGS,
                    match=models.MatchAny(any=[str(t) for t in tags]),
                )
            )

        if not must_conditions:
            return None

        return models.Filter(must=must_conditions)

    async def hybrid_search(
        self,
        query_dense: list[float],
        query_sparse: DomainSparseVector,
        filters: dict[str, Any] | None = None,
        limit: int = 20,
    ) -> EvidencePackage:
        qdrant_filter = self._build_filter(filters or {})

        qdrant_sparse_query = models.SparseVector(
            indices=query_sparse.indices, values=query_sparse.values
        )

        try:
            response = await self.client.query_points(
                collection_name=COLLECTION_NAME,
                prefetch=[
                    models.Prefetch(
                        query=query_dense,
                        using=DENSE_VECTOR_NAME,
                        limit=limit,
                        filter=qdrant_filter,
                    ),
                    models.Prefetch(
                        query=qdrant_sparse_query,
                        using=SPARSE_VECTOR_NAME,
                        limit=limit,
                        filter=qdrant_filter,
                    ),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=limit,
                with_payload=True,
            )
        except Exception as e:
            logger.error(f"Qdrant hybrid search failed: {e}")
            return EvidencePackage(diagnostics={"error": str(e)})

        chunks: list[Chunk] = []
        tables: list[Table] = []

        for point in response.points:
            payload = point.payload or {}
            try:
                doc_id_str = payload.get(PAYLOAD_DOC_ID, "")
                chunk_id_str = payload.get(PAYLOAD_CHUNK_ID, "")
                if not doc_id_str or not chunk_id_str:
                    logger.warning(f"Skipping malformed point {point.id}")
                    continue
                doc_id = DocumentId(doc_id_str)
                chunk_id = ChunkId(chunk_id_str)
            except DomainError as e:
                logger.warning(f"Skipping malformed point {point.id}: {e}")
                continue

            page = int(payload.get(PAYLOAD_PAGE, 0))
            text = payload.get("text", "")
            section = payload.get("section")
            parent_id = payload.get("parent_id")
            doc_name = payload.get(PAYLOAD_DOC_NAME, "unknown.pdf")
            access_tags = payload.get(PAYLOAD_ACCESS_TAGS, [])
            is_table = bool(payload.get("is_table", False))

            chunk = Chunk(
                id=chunk_id,
                document_id=doc_id,
                text=text,
                page=page,
                section=section,
                parent_id=parent_id,
                metadata={
                    "doc_name": doc_name,
                    "access_tags": access_tags,
                    "is_table": is_table,
                },
            )
            chunks.append(chunk)

            if is_table and page >= 1:
                try:
                    tables.append(
                        Table(
                            document_id=doc_id,
                            page_range=PageRange(start=page, end=page),
                            markdown_content=text,
                            # M8: confidence is left None. Qdrant only stores
                            # what the parser chose to persist; there is no
                            # source of truth for a per-table confidence at
                            # read time, so we do not fabricate one.
                            section=section,
                        )
                    )
                except DomainError as e:
                    logger.warning(f"Could not build Table from point {point.id}: {e}")

        return EvidencePackage(
            chunks=chunks,
            tables=tables,
            diagnostics={"raw_results": str(len(chunks))},
        )

    async def delete_by_document(self, document_id: str) -> None:
        await self.client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=models.Filter(
                must=[
                    models.FieldCondition(
                        key=PAYLOAD_DOC_ID,
                        match=models.MatchValue(value=document_id),
                    )
                ]
            ),
        )
