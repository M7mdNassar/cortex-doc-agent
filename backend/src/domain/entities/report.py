from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class ReportStatus(StrEnum):
    PENDING = "pending"
    PLANNING = "planning"
    RESEARCHING = "researching"
    DESIGNING = "designing"
    RENDERING = "rendering"
    READY = "ready"
    FAILED = "failed"


@dataclass
class Report:
    id: str
    title: str
    status: ReportStatus = ReportStatus.PENDING
    pdf_path: str | None = None
    size_bytes: int | None = None
    page_count: int | None = None
    error_message: str | None = None
    template: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
