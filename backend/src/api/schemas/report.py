from pydantic import BaseModel, Field


class GenerateReportRequest(BaseModel):
    request: str = Field(min_length=5, max_length=2000)
    title: str | None = Field(default=None, max_length=200)
    template_hint: str | None = Field(default=None, max_length=40)


class ReportResponse(BaseModel):
    id: str
    title: str
    status: str
    template: str | None
    page_count: int | None
    size_bytes: int | None
    error_message: str | None
    created_at: str
    download_url: str | None = None
