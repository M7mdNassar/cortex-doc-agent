from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities.chunk import Chunk
from src.domain.ports.chunk_repository import ChunkRepository as IChunkRepository
from src.domain.value_objects.chunk_id import ChunkId
from src.domain.value_objects.document_id import DocumentId
from src.infrastructure.relational.models import ChunkModel, DocumentModel


class ChunkRepository(IChunkRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def save_batch(self, chunks: list[Chunk]) -> None:
        """Idempotent batch insert — safe to retry after a partial failure."""
        if not chunks:
            return

        rows = [
            {
                "id": str(c.id),
                "document_id": str(c.document_id),
                "text": c.text,
                "page": c.page,
                "section": c.section,
                "parent_id": c.parent_id,
            }
            for c in chunks
        ]
        stmt = sqlite_insert(ChunkModel).values(rows)
        stmt = stmt.on_conflict_do_nothing(index_elements=["id"])
        await self.session.execute(stmt)
        await self.session.commit()

    async def get_by_document(self, doc_id: DocumentId) -> list[Chunk]:
        # Join against documents so we can attach doc_name metadata.
        stmt = (
            select(ChunkModel, DocumentModel)
            .join(DocumentModel, ChunkModel.document_id == DocumentModel.id)
            .where(ChunkModel.document_id == str(doc_id))
        )
        result = await self.session.execute(stmt)

        chunks: list[Chunk] = []
        for chunk_model, doc_model in result.all():
            chunks.append(
                Chunk(
                    id=ChunkId(chunk_model.id),
                    document_id=DocumentId(chunk_model.document_id),
                    text=chunk_model.text,
                    page=chunk_model.page,
                    section=chunk_model.section,
                    parent_id=chunk_model.parent_id,
                    metadata={
                        "doc_name": doc_model.name,
                        "access_tags": (
                            doc_model.access_tags.split(",")
                            if doc_model.access_tags
                            else []
                        ),
                        "is_table": False,
                    },
                )
            )
        return chunks

    async def delete_by_document(self, doc_id: DocumentId) -> None:
        stmt = delete(ChunkModel).where(ChunkModel.document_id == str(doc_id))
        await self.session.execute(stmt)
        await self.session.commit()
