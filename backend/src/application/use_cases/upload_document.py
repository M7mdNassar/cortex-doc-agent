import asyncio
import contextlib
import hashlib
import uuid
from pathlib import Path

import aiofiles
import structlog
from sqlalchemy.exc import IntegrityError

from src.core.config import settings
from src.domain.entities.document import Document, DocumentStatus
from src.domain.entities.job import Job, JobStatus
from src.domain.ports.document_repository import DocumentRepository
from src.domain.ports.job_repository import JobRepository
from src.domain.value_objects.document_id import DocumentId

logger = structlog.get_logger(__name__)


class UploadDocumentUseCase:
    def __init__(self, doc_repo: DocumentRepository, job_repo: JobRepository):
        self.doc_repo = doc_repo
        self.job_repo = job_repo

    async def execute(
        self, file_name: str, file_type: str, file_bytes: bytes
    ) -> tuple[Document, Job]:
        # 1. Checksum & dedup
        checksum = hashlib.sha256(file_bytes).hexdigest()
        existing_doc = await self.doc_repo.get_by_checksum(checksum)
        if existing_doc:
            return await self._handle_existing_doc(existing_doc)

        # 2. Save file
        doc_id = DocumentId.generate()
        save_path = Path(settings.DATA_DIR) / "uploads" / f"{doc_id}.{file_type}"
        save_path.parent.mkdir(parents=True, exist_ok=True)

        async with aiofiles.open(save_path, "wb") as f:
            await f.write(file_bytes)

        # 3. Build entities
        doc = Document(
            id=doc_id,
            name=file_name,
            file_type=file_type,
            checksum=checksum,
            status=DocumentStatus.QUEUED,
        )
        job = Job(job_id=str(uuid.uuid4()), document_id=doc_id, status=JobStatus.QUEUED)

        # 4. Persist — guard against race-condition duplicates
        try:
            await self.doc_repo.save(doc)
            await self.job_repo.save(job)
        except IntegrityError:
            existing = await self.doc_repo.get_by_checksum(checksum)
            if existing:
                with contextlib.suppress(OSError):
                    save_path.unlink()
                return await self._handle_existing_doc(existing)
            raise

        # 5. Enqueue — broker failure marks the job FAILED, never orphaned
        await self._enqueue_ingestion(doc.id, file_type, job)

        return doc, job

    async def _handle_existing_doc(self, existing: Document) -> tuple[Document, Job]:
        """Return a COMPLETED job only if the doc is actually INDEXED.

        Old behavior fabricated a COMPLETED job for any existing checksum —
        including docs still in-flight or previously FAILED — which made
        /jobs lie about ingestion. This path either short-circuits (INDEXED)
        or re-enqueues with a fresh job (QUEUED / PARSING / EMBEDDING / FAILED).
        """
        if existing.status == DocumentStatus.INDEXED:
            job = Job(
                job_id=str(uuid.uuid4()),
                document_id=existing.id,
                status=JobStatus.COMPLETED,
            )
            await self.job_repo.save(job)
            return existing, job

        # In-flight or previously failed — re-enqueue with a fresh job.
        job = Job(
            job_id=str(uuid.uuid4()),
            document_id=existing.id,
            status=JobStatus.QUEUED,
        )
        await self.job_repo.save(job)
        await self._enqueue_ingestion(existing.id, existing.file_type, job)
        return existing, job

    async def _enqueue_ingestion(self, doc_id: DocumentId, file_type: str, job: Job) -> None:
        """Enqueue, or mark the job FAILED if the broker is unreachable.

        Doc + Job rows are already committed before we get here; a broker
        outage must not leave them permanently QUEUED with no error signal.
        We mark the *job* FAILED (the doc stays QUEUED — no state has been
        inferred about ingestion yet), so ``/jobs/{id}`` reports the truth.
        """
        save_path = Path(settings.DATA_DIR) / "uploads" / f"{doc_id}.{file_type}"
        if not save_path.exists():
            job.status = JobStatus.FAILED
            job.error = "Original file missing on disk"
            await self.job_repo.save(job)
            return

        try:
            # Local import avoids a circular import at module load.
            from src.infrastructure.queue.tasks import ingest_document_task

            await asyncio.to_thread(
                ingest_document_task.delay,
                str(doc_id),
                str(save_path),
                job.job_id,
            )
        except Exception as e:
            logger.exception(f"Failed to enqueue ingestion for {doc_id}: {e}")
            job.status = JobStatus.FAILED
            job.error = f"Queue unavailable: {e}"
            await self.job_repo.save(job)
