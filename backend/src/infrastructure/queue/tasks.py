import asyncio

import structlog

from src.application.ingestion.pipeline import IngestionPipeline
from src.domain.entities.job import JobStatus
from src.domain.exceptions import IngestionError
from src.domain.value_objects.document_id import DocumentId
from src.infrastructure.embeddings.bge_adapter import BGEAdapter
from src.infrastructure.embeddings.bm25_adapter import BM25SparseAdapter
from src.infrastructure.queue.celery_app import celery_task
from src.infrastructure.relational.db import AsyncSessionLocal
from src.infrastructure.relational.repositories.chunk_repository import (
    ChunkRepository,
)
from src.infrastructure.relational.repositories.document_repository import (
    DocumentRepository,
)
from src.infrastructure.relational.repositories.job_repository import JobRepository
from src.infrastructure.vector_store.qdrant_adapter import QdrantAdapter

logger = structlog.get_logger(__name__)


@celery_task("ingest_document")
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

    # AsyncQdrantClient binds to the current event loop. Each Celery task runs
    # in a fresh loop via asyncio.run(), so a process-global singleton would
    # leak cross-loop resources. Per-task create + close is the correct
    # pattern; the try/finally below is the ONLY correct place to close.
    vector_store = QdrantAdapter()

    # Capture the outcome, then update the job ONCE outside the try/except.
    # Otherwise, if the ingestion succeeds but `_update_job_status(COMPLETED)`
    # itself raises (DB blip), the except handler would incorrectly mark the
    # job FAILED even though the document is INDEXED — an inconsistency the
    # frontend would surface as "failed" on a doc that is ready to query.
    succeeded = False
    error_message: str | None = None

    try:
        async with AsyncSessionLocal() as session:
            doc_repo = DocumentRepository(session)
            chunk_repo = ChunkRepository(session)
            embedder = BGEAdapter()
            sparse_embedder = BM25SparseAdapter()

            pipeline = IngestionPipeline(
                doc_repo=doc_repo,
                chunk_repo=chunk_repo,
                vector_store=vector_store,
                embedder=embedder,
                sparse_embedder=sparse_embedder,
            )

            # Contract (pipeline.py): returns normally IFF the doc is INDEXED;
            # raises IngestionError otherwise, after marking the doc FAILED.
            await pipeline.run(DocumentId(document_id), file_path)

        succeeded = True

    except IngestionError as e:
        error_message = str(e)
        logger.error(f"Ingestion failed for {document_id} (job {job_id}): {e}")

    except Exception as e:
        error_message = str(e)
        logger.exception(f"Unexpected failure for {document_id} (job {job_id}): {e}")

    finally:
        # Prevents the AsyncQdrantClient (httpx pool) from leaking across
        # Celery tasks. Failure to close must not mask the task result.
        try:
            await vector_store.client.close()
        except Exception as close_err:
            logger.warning(f"Failed to close Qdrant client: {close_err}")

    # Status update runs exactly once, with a truthful outcome, AFTER the
    # client is closed. A failure here is a genuine Celery task failure
    # (broker/DB problem) — that's the right behaviour for acks_late.
    await _update_job_status(
        job_id,
        JobStatus.COMPLETED if succeeded else JobStatus.FAILED,
        error_message,
    )

    if succeeded:
        logger.info(f"Finished ingestion for {document_id} (job {job_id})")
