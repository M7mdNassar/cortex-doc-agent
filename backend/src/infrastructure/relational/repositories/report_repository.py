from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities.report import Report, ReportStatus
from src.domain.ports.report_repository import ReportRepository as IReportRepository
from src.infrastructure.relational.models import ReportModel


class ReportRepository(IReportRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def save(self, report: Report) -> None:
        model = await self.session.get(ReportModel, report.id)
        if model:
            model.title = report.title
            model.status = report.status.value
            model.template = report.template
            model.pdf_path = report.pdf_path
            model.size_bytes = report.size_bytes
            model.page_count = report.page_count
            model.error_message = report.error_message
        else:
            model = ReportModel(
                id=report.id,
                title=report.title,
                status=report.status.value,
                template=report.template,
                pdf_path=report.pdf_path,
                size_bytes=report.size_bytes,
                page_count=report.page_count,
                error_message=report.error_message,
            )
            self.session.add(model)
        await self.session.commit()

    async def get(self, report_id: str) -> Report | None:
        model = await self.session.get(ReportModel, report_id)
        return self._to_domain(model) if model else None

    async def list_all(self, limit: int = 50) -> list[Report]:
        stmt = select(ReportModel).order_by(ReportModel.created_at.desc()).limit(limit)
        result = await self.session.execute(stmt)
        return [self._to_domain(m) for m in result.scalars().all()]

    async def delete(self, report_id: str) -> None:
        await self.session.execute(delete(ReportModel).where(ReportModel.id == report_id))
        await self.session.commit()

    @staticmethod
    def _to_domain(m: ReportModel) -> Report:
        return Report(
            id=m.id,
            title=m.title,
            status=ReportStatus(m.status),
            template=m.template,
            pdf_path=m.pdf_path,
            size_bytes=m.size_bytes,
            page_count=m.page_count,
            error_message=m.error_message,
            created_at=m.created_at,
            updated_at=m.updated_at,
        )
