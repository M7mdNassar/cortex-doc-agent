import os
from pathlib import Path

import structlog

from src.core.config import settings
from src.core.errors import NotFoundError
from src.domain.ports.chunk_repository import ChunkRepository
from src.domain.ports.document_repository import DocumentRepository
from src.domain.ports.vector_store import VectorStore
from src.domain.value_objects.document_id import DocumentId

logger = structlog.get_logger(__name__)


class DeleteDocumentUseCase:
    """Idempotent document deletion across Qdrant, SQLite, and the filesystem.

    Deletion order matters:
      1. Qdrant vectors (idempotent, best-effort — if it fails, the app
         still works, just with orphan vectors that delete_by_document will
         eventually clean up on retry).
      2. SQLite chunks — MUST precede the doc delete because the FK has no
         DB-level ON DELETE CASCADE. Using the repository's bulk delete here
         is O(1) vs the O(n) ORM-cascade path.
      3. Document row — ORM cascade is now a no-op (chunks already gone)
         but remains as a defensive net.
      4. File on disk.
    """

    def __init__(
        self,
        doc_repo: DocumentRepository,
        chunk_repo: ChunkRepository,
        vector_store: VectorStore,
    ):
        self.doc_repo = doc_repo
        self.chunk_repo = chunk_repo
        self.vector_store = vector_store

    async def execute(self, doc_id: DocumentId) -> None:
        doc = await self.doc_repo.get(doc_id)
        if not doc:
            raise NotFoundError("Document", str(doc_id))

        # 1. Vectors — best-effort. Losing this is recoverable via retry; a
        #    failure here must not block the DB cleanup below.
        try:
            await self.vector_store.delete_by_document(str(doc_id))
        except Exception as e:
            logger.warning(f"Vector store delete failed for {doc_id}: {e}")

        # 2. Chunks — MUST run before doc delete (no DB-level CASCADE). A
        #    failure here is fatal: we cannot leave orphan rows behind.
        await self.chunk_repo.delete_by_document(doc_id)

        # 3. Doc row — cascade now sees zero chunks and completes in O(1).
        await self.doc_repo.delete(doc_id)

        # 4. File — best-effort.
        file_path = Path(settings.DATA_DIR) / "uploads" / f"{doc_id}.{doc.file_type}"
        if file_path.exists():
            try:
                os.remove(file_path)
            except Exception as e:
                logger.error(f"Failed to delete raw file {file_path}: {e}")
