import asyncio

import structlog

from src.application.agents.analyst.analyst_agent import AnalystAgent
from src.application.agents.answer.answer_agent import AnswerAgent
from src.application.agents.report.content_agent import ContentAgent
from src.application.agents.report.design_agent import DesignAgent
from src.application.agents.report.orchestrator import ReportOrchestrator
from src.application.agents.retriever.retriever_agent import RetrieverAgent
from src.application.ingestion.pipeline import IngestionPipeline
from src.application.tools.calculator import Calculator
from src.application.tools.data_analysis import DataAnalysis
from src.application.tools.document_comparison import DocumentComparison
from src.application.tools.registry import ToolRegistry
from src.application.tools.table_extractor import TableExtractor
from src.application.use_cases.generate_report import GenerateReportUseCase
from src.domain.entities.job import JobStatus
from src.domain.entities.report import ReportStatus
from src.domain.exceptions import IngestionError
from src.domain.value_objects.document_id import DocumentId
from src.infrastructure.embeddings.bge_adapter import BGEAdapter
from src.infrastructure.embeddings.bm25_adapter import BM25SparseAdapter
from src.infrastructure.llm.router import LLMRouter
from src.infrastructure.queue.celery_app import celery_task
from src.infrastructure.relational.db import AsyncSessionLocal
from src.infrastructure.relational.repositories.chunk_repository import ChunkRepository
from src.infrastructure.relational.repositories.document_repository import (
    DocumentRepository,
)
from src.infrastructure.relational.repositories.job_repository import JobRepository
from src.infrastructure.relational.repositories.report_repository import (
    ReportRepository,
)
from src.infrastructure.reports.storage import ReportStorage
from src.infrastructure.reports.weasyprint_renderer import WeasyPrintRenderer
from src.infrastructure.rerankers.cross_encoder_adapter import CrossEncoderAdapter
from src.infrastructure.vector_store.qdrant_adapter import QdrantAdapter

logger = structlog.get_logger(__name__)


# --------------------------------------------------------------------------- #
# Ingestion task                                                              #
# --------------------------------------------------------------------------- #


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
    # leak cross-loop resources. Per-task create + close is the only correct
    # pattern for loop-bound async clients.
    vector_store = QdrantAdapter()

    # Capture the outcome, then update the job ONCE outside the try/except.
    # Otherwise a transient DB failure on the COMPLETED write would fall into
    # the except branch and incorrectly mark an INDEXED document's job FAILED.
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

    await _update_job_status(
        job_id,
        JobStatus.COMPLETED if succeeded else JobStatus.FAILED,
        error_message,
    )

    if succeeded:
        logger.info(f"Finished ingestion for {document_id} (job {job_id})")


# --------------------------------------------------------------------------- #
# Report generation task                                                      #
# --------------------------------------------------------------------------- #


@celery_task("generate_report")
def generate_report_task(
    report_id: str,
    request: str,
    title: str | None,
    template_hint: str | None,
) -> None:
    asyncio.run(_generate_report_async(report_id, request, title, template_hint))


async def _generate_report_async(
    report_id: str,
    request: str,
    title: str | None,
    template_hint: str | None,
) -> None:
    logger.info(f"Starting report generation {report_id}")

    # Fresh Qdrant client and fresh LLMRouter per task — both bind to the
    # event loop created by asyncio.run(), and re-using them across tasks
    # would raise "Event loop is closed".
    vector_store = QdrantAdapter()
    llm = LLMRouter()

    try:
        async with AsyncSessionLocal() as session:
            registry = ToolRegistry()
            registry.register(Calculator())
            registry.register(DocumentComparison())
            registry.register(TableExtractor())
            registry.register(DataAnalysis())

            retriever = RetrieverAgent(
                BGEAdapter(),
                BM25SparseAdapter(),
                vector_store,
                CrossEncoderAdapter(),
            )

            orchestrator = ReportOrchestrator(
                llm=llm,
                content_agent=ContentAgent(
                    retriever=retriever,
                    analyst=AnalystAgent(llm, registry),
                    answer_agent=AnswerAgent(llm),
                ),
                design_agent=DesignAgent(llm),
                renderer=WeasyPrintRenderer(),
            )

            use_case = GenerateReportUseCase(
                orchestrator=orchestrator,
                report_repo=ReportRepository(session),
                storage=ReportStorage(),
            )

            # GenerateReportUseCase.execute already handles per-stage errors
            # and publishes progress via Redis pub/sub. A crash inside it
            # (e.g. DB write failure) is caught here so the report is never
            # left stuck in PENDING/RENDERING forever.
            await use_case.execute(report_id, request, title, template_hint)

        logger.info(f"Finished report generation {report_id}")

    except Exception as e:
        logger.exception(f"Report task crashed for {report_id}: {e}")
        # GenerateReportUseCase marks FAILED for its own errors — this is
        # the safety net for failures *before* the use case runs (e.g. DB
        # connect failure while opening the session).
        try:
            async with AsyncSessionLocal() as session:
                repo = ReportRepository(session)
                report = await repo.get(report_id)
                if report and report.status not in (
                    ReportStatus.READY,
                    ReportStatus.FAILED,
                ):
                    report.status = ReportStatus.FAILED
                    report.error_message = str(e)[:500]
                    await repo.save(report)
        except Exception as save_err:
            logger.error(f"Failed to mark report {report_id} as FAILED: {save_err}")

    finally:
        try:
            await vector_store.client.close()
        except Exception as close_err:
            logger.warning(f"Failed to close Qdrant client: {close_err}")
