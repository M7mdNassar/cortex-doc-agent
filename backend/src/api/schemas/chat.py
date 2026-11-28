from pydantic import BaseModel


class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None


class CitationSchema(BaseModel):
    doc_id: str
    doc_name: str
    page: int
    section: str | None = None
    chunk_id: str
    quote: str


class ChatResponse(BaseModel):
    answer: str
    state: str
    loops: int
    citations: list[CitationSchema]
    tools_used: list[str]
    evidence_count: int
    conversation_id: str | None = None
