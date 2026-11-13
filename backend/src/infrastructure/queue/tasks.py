import asyncio

import structlog

from src.application.ingestion.pipeline import IngestionPipeline
from src.domain.entities.job import JobStatus
from src.domain.value_objects.document_id import DocumentId
from src.infrastructure.embeddings.bge_adapter import BGEAdapter
from src.infrastructure.embeddings.bm25_adapter import BM25SparseAdapter
from src.infrastructure.queue.celery_app import celery_app
from src.infrastructure.relational.db import AsyncSessionLocal
from src.infrastructure.relational.repositories.chunk_repository import ChunkRepository
from src.infrastructure.relational.repositories.document_repository import DocumentRepository
from src.infrastructure.relational.repositories.job_repository import JobRepository
from src.infrastructure.vector_store.qdrant_adapter import QdrantAdapter

logger = structlog.get_logger(__name__)


@celery_app.task(name="ingest_document")  # type: ignore
def ingest_document_task(document_id: str, file_path: str, job_id: str) -> None:
    asyncio.run(_ingest_document_async(document_id, file_path, job_id))


async def _update_job_status(job_id: str, status: JobStatus, error: str | None = None) -> None:
    async with AsyncSessionLocal() as session:
        repo = JobRepository(session)
        job = await repo.get(job_id)
        if job:
            job.status = status
            job.error = error
            await repo.save(job)


async def _ingest_document_async(document_id: str, file_path: str, job_id: str) -> None:
    logger.info(f"Starting ingestion for {document_id} (job {job_id})")
    await _update_job_status(job_id, JobStatus.PROCESSING)

    try:
        async with AsyncSessionLocal() as session:
            doc_repo = DocumentRepository(session)
            chunk_repo = ChunkRepository(session)
            vector_store = QdrantAdapter()
            embedder = BGEAdapter()
            sparse_embedder = BM25SparseAdapter()

            pipeline = IngestionPipeline(
                doc_repo=doc_repo,
                chunk_repo=chunk_repo,
                vector_store=vector_store,
                embedder=embedder,
                sparse_embedder=sparse_embedder,
            )

            await pipeline.run(DocumentId(document_id), file_path)

        await _update_job_status(job_id, JobStatus.COMPLETED)
        logger.info(f"Finished ingestion for {document_id}")

    except Exception as e:
        logger.exception(f"Ingestion failed for {document_id}: {e}")
        await _update_job_status(job_id, JobStatus.FAILED, str(e))
