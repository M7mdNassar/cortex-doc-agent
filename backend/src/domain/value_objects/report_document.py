from datetime import UTC, datetime

from pydantic import BaseModel, Field

from .content_block import ContentBlock


class CitedSource(BaseModel):
    doc_id: str
    doc_name: str
    page: int


class ReportSection(BaseModel):
    title: str
    level: int = Field(default=1, ge=1, le=2)
    blocks: list[ContentBlock]
    page_break_before: bool = False


class ReportDocument(BaseModel):
    title: str
    subtitle: str | None = None
    author: str | None = None
    date: datetime = Field(default_factory=lambda: datetime.now(UTC))
    abstract: str | None = None
    sections: list[ReportSection]
    sources: list[CitedSource] = []
