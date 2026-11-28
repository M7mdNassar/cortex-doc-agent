import json

import structlog

from src.application.agents.report.orchestrator import ReportOrchestrator
from src.domain.entities.report import ReportStatus
from src.domain.ports.report_repository import ReportRepository
from src.infrastructure.cache.redis_client import get_redis_client
from src.infrastructure.reports.storage import ReportStorage

logger = structlog.get_logger(__name__)


class GenerateReportUseCase:
    """Runs the full report pipeline and publishes progress to Redis pub/sub.

    The SSE handler in the API subscribes to ``report:{id}:progress`` and
    re-emits each message as an SSE frame. If the client disconnects, the
    report keeps generating — the PDF can be downloaded later.
    """

    def __init__(
        self,
        orchestrator: ReportOrchestrator,
        report_repo: ReportRepository,
        storage: ReportStorage,
    ) -> None:
        self.orchestrator = orchestrator
        self.report_repo = report_repo
        self.storage = storage

    async def execute(
        self,
        report_id: str,
        request: str,
        title: str | None = None,
        template_hint: str | None = None,
    ) -> None:
        redis = get_redis_client()
        channel = f"report:{report_id}:progress"

        async def _publish(event: dict) -> None:
            await redis.publish(channel, json.dumps(event, default=str))

        report = await self.report_repo.get(report_id)
        if report is None:
            logger.error(f"Report {report_id} disappeared before execution")
            return

        try:
            async for event in self.orchestrator.generate(request, title, template_hint):
                if event["event"] == "stage":
                    status = {
                        "planning": ReportStatus.PLANNING,
                        "researching": ReportStatus.RESEARCHING,
                        "designing": ReportStatus.DESIGNING,
                        "rendering": ReportStatus.RENDERING,
                    }.get(event["stage"])
                    if status:
                        report.status = status
                        await self.report_repo.save(report)
                    await _publish(event)

                elif event["event"] == "pdf_ready":
                    pdf_path = self.storage.write(report_id, event["pdf_bytes"])
                    report.status = ReportStatus.READY
                    report.pdf_path = str(pdf_path)
                    report.size_bytes = pdf_path.stat().st_size
                    report.page_count = event["page_count"]
                    report.template = event["spec"]["template"]
                    await self.report_repo.save(report)

                    await _publish(
                        {
                            "event": "pdf_ready",
                            "report_id": report_id,
                            "page_count": report.page_count,
                            "size_bytes": report.size_bytes,
                            "template": report.template,
                            "download_url": f"/reports/{report_id}/download",
                        }
                    )

                else:
                    await _publish(event)

        except Exception as e:
            logger.exception(f"Report {report_id} failed: {e}")
            report.status = ReportStatus.FAILED
            report.error_message = str(e)[:500]
            await self.report_repo.save(report)
            await _publish(
                {
                    "event": "error",
                    "stage": report.status.value,
                    "message": str(e)[:500],
                }
            )
