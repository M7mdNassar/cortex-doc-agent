from pathlib import Path

import structlog

from src.domain.entities.document import DocumentStatus
from src.domain.exceptions import IngestionError
from src.domain.ports.chunk_repository import ChunkRepository
from src.domain.ports.document_repository import DocumentRepository
from src.domain.ports.embedder import Embedder
from src.domain.ports.sparse_embedder import SparseEmbedder
from src.domain.ports.vector_store import VectorStore
from src.domain.value_objects.document_id import DocumentId
from src.infrastructure.parsers.factory import parser_factory

from .chunker import Chunker
from .cleaner import TextCleaner

logger = structlog.get_logger(__name__)


class IngestionPipeline:
    """Parse → clean → chunk → embed → persist a document.

    Contract:
      * Returns normally **iff** the document ended up ``INDEXED``.
      * On any failure, the document is marked ``FAILED`` in the DB and an
        ``IngestionError`` is raised. Callers (see ``tasks``) use this to
        decide whether the associated ``Job`` is ``COMPLETED`` or ``FAILED``.
    """

    def __init__(
        self,
        doc_repo: DocumentRepository,
        chunk_repo: ChunkRepository,
        vector_store: VectorStore,
        embedder: Embedder,
        sparse_embedder: SparseEmbedder,
    ):
        self.doc_repo = doc_repo
        self.chunk_repo = chunk_repo
        self.vector_store = vector_store
        self.embedder = embedder
        self.sparse_embedder = sparse_embedder
        self.chunker = Chunker()
        self.cleaner = TextCleaner()

    async def run(self, doc_id: DocumentId, file_path: str) -> None:
        doc = await self.doc_repo.get(doc_id)
        if not doc:
            raise IngestionError(f"Document {doc_id} not found.")

        # Idempotency: a retried task that arrives after a previous success
        # must not re-parse / re-embed / re-upsert. This is the only status
        # for which we short-circuit; FAILED / PARSING / EMBEDDING all allow
        # recovery attempts (see Document.mark_parsing).
        if doc.status == DocumentStatus.INDEXED:
            logger.info(f"Document {doc_id} is already INDEXED — skipping re-ingestion.")
            return

        # Transition to PARSING *outside* the try: if this raises (e.g. the
        # doc is in an unexpected state), we must NOT overwrite its status
        # with FAILED — that would corrupt a document we don't understand.
        doc.mark_parsing()
        await self.doc_repo.save(doc)

        try:
            # 1. Parse
            path = Path(file_path)
            parser = parser_factory.get_parser(doc.file_type)
            raw_elements = await parser.parse(path)

            # 2. Clean
            elements = self.cleaner.clean(raw_elements)

            # 3. Embedding status
            page_count = max((e.page for e in elements), default=1)
            doc.mark_embedding(page_count)
            await self.doc_repo.save(doc)

            # 4. Chunk
            chunks = self.chunker.chunk(doc_id, doc.name, elements, access_tags=doc.access_tags)

            if not chunks:
                reason = "No extractable content (empty, unparseable, or image-only document)."
                doc.mark_failed(reason)
                await self.doc_repo.save(doc)
                raise IngestionError(reason)

            # 5. Embed (dense + sparse — both offload to threads)
            texts = [c.text for c in chunks]
            dense_vectors = await self.embedder.embed_documents(texts)
            sparse_vectors = await self.sparse_embedder.embed_documents(texts)

            # 6. Store
            await self.chunk_repo.save_batch(chunks)
            await self.vector_store.upsert(chunks, dense_vectors, sparse_vectors)

            # 7. Mark indexed
            doc.mark_indexed()
            await self.doc_repo.save(doc)

        except IngestionError:
            # Already marked FAILED above (empty-chunks case) — propagate.
            raise

        except Exception as e:
            logger.exception(f"Ingestion failed for {doc_id}: {e}")
            try:
                doc.mark_failed(str(e))
                await self.doc_repo.save(doc)
            except Exception as save_err:
                logger.error(f"Failed to persist failure state for {doc_id}: {save_err}")
            raise IngestionError(f"Ingestion failed: {e}") from e
