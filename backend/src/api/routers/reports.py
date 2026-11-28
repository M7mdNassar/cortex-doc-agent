import asyncio
import json
import uuid
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, StreamingResponse

from src.api.dependencies.providers import (
    get_report_repo,
    get_report_storage,
)
from src.api.schemas.report import GenerateReportRequest, ReportResponse
from src.core.errors import NotFoundError
from src.domain.entities.report import Report, ReportStatus
from src.domain.ports.report_repository import ReportRepository
from src.infrastructure.cache.redis_client import get_redis_client
from src.infrastructure.reports.storage import ReportStorage

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.post("/stream")
async def generate_stream(
    body: GenerateReportRequest,
    report_repo: Annotated[ReportRepository, Depends(get_report_repo)],
) -> StreamingResponse:
    report_id = f"rpt_{uuid.uuid4().hex}"
    report = Report(id=report_id, title=body.title or body.request[:80])
    await report_repo.save(report)

    # Enqueue before subscribing — if the worker is fast, the early events
    # may arrive before we subscribe, but the report row is already visible
    # via GET /reports/{id}, so the client can recover.
    from src.infrastructure.queue.tasks import generate_report_task

    generate_report_task.delay(report_id, body.request, body.title, body.template_hint)

    async def event_stream():
        # Always send the report_id first — the client needs it for recovery.
        yield (
            f"event: created\ndata: {json.dumps({'report_id': report_id, 'status': 'pending'})}\n\n"
        )

        redis = get_redis_client()
        pubsub = redis.pubsub()
        await pubsub.subscribe(f"report:{report_id}:progress")
        try:
            async with asyncio.timeout(600):
                async for message in pubsub.listen():
                    if message["type"] != "message":
                        continue
                    data = message["data"]
                    if isinstance(data, bytes):
                        data = data.decode()
                    try:
                        parsed = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    yield f"event: {parsed.get('event', 'progress')}\ndata: {data}\n\n"
                    if parsed.get("event") in ("pdf_ready", "error"):
                        return
        except TimeoutError:
            yield (
                "event: error\n"
                f"data: {json.dumps({'message': 'Generation timed out after 10 minutes'})}\n\n"
            )
        finally:
            try:
                await pubsub.unsubscribe()
                await pubsub.close()
            except Exception:
                pass

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("")
async def list_reports(
    report_repo: Annotated[ReportRepository, Depends(get_report_repo)],
) -> list[ReportResponse]:
    reports = await report_repo.list_all()
    return [ReportResponse(**_to_response(r)) for r in reports]


@router.get("/{report_id}")
async def get_report(
    report_id: str,
    report_repo: Annotated[ReportRepository, Depends(get_report_repo)],
) -> ReportResponse:
    report = await report_repo.get(report_id)
    if not report:
        raise NotFoundError("Report", report_id)
    return ReportResponse(**_to_response(report))


@router.get("/{report_id}/download")
async def download_report(
    report_id: str,
    report_repo: Annotated[ReportRepository, Depends(get_report_repo)],
    storage: Annotated[ReportStorage, Depends(get_report_storage)],
) -> FileResponse:
    report = await report_repo.get(report_id)
    if not report:
        raise NotFoundError("Report", report_id)
    if report.status != ReportStatus.READY:
        raise NotFoundError("Report PDF (not ready)", report_id)

    path = storage.path_for(report_id)
    if not path.exists():
        raise NotFoundError("Report file", report_id)

    safe_title = "".join(c for c in report.title if c.isalnum() or c in " -_").strip() or "report"

    return FileResponse(
        str(path),
        media_type="application/pdf",
        filename=f"{safe_title}.pdf",
    )


def _to_response(r: Report) -> dict:
    return {
        "id": r.id,
        "title": r.title,
        "status": r.status.value,
        "template": r.template,
        "page_count": r.page_count,
        "size_bytes": r.size_bytes,
        "error_message": r.error_message,
        "created_at": r.created_at.isoformat(),
        "download_url": (f"/reports/{r.id}/download" if r.status == ReportStatus.READY else None),
    }
