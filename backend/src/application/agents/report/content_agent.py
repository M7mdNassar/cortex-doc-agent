import structlog

from src.application.agents.analyst.analyst_agent import AnalystAgent
from src.application.agents.answer.answer_agent import AnswerAgent
from src.application.agents.retriever.retriever_agent import RetrieverAgent
from src.domain.entities.evidence import EvidencePackage
from src.domain.value_objects.content_block import ContentBlock
from src.infrastructure.reports.markdown_blocks import markdown_to_blocks

logger = structlog.get_logger(__name__)

_SECTION_PROMPT = """You are a senior research analyst writing one section of a professional report.

Question to answer: {question}

Instructions:
- Answer concisely and directly, in 200-500 words.
- Use markdown formatting: lists, tables, code blocks, blockquotes as appropriate.
- Cite factual claims inline using [doc_name, p. N] — the exact format.
- Do NOT include a section heading — the renderer adds it.
- Do NOT write a preamble like "In this section..." or a conclusion like "In conclusion...".
- Do NOT use LaTeX. Plain text math only.
- If the context is unrelated, write a single sentence stating that no evidence was found.
"""


class ContentAgent:
    """Per-section RAG researcher.

    Reuses the existing retriever + analyst + answer agent — identical
    citations, identical verifier behavior — so reports cite the same way
    the chat does.
    """

    MAX_RESEARCH_ROUNDS = 2

    def __init__(
        self,
        retriever: RetrieverAgent,
        analyst: AnalystAgent,
        answer_agent: AnswerAgent,
    ) -> None:
        self.retriever = retriever
        self.analyst = analyst
        self.answer_agent = answer_agent

    async def research_section(
        self,
        question: str,
        filters: dict | None = None,
    ) -> tuple[str, list[ContentBlock], list[dict]]:
        """Return (raw_markdown, blocks, cited_sources)."""
        current_query = question
        evidence = EvidencePackage()
        analysis_context = ""

        for loop in range(self.MAX_RESEARCH_ROUNDS):
            evidence = await self.retriever.retrieve(current_query, filters or {})
            if evidence.is_empty:
                break
            analysis = await self.analyst.analyze(question, evidence)
            analysis_context += analysis.accumulated_context
            if analysis.has_enough_evidence:
                break
            if loop + 1 < self.MAX_RESEARCH_ROUNDS and analysis.follow_up_query:
                current_query = analysis.follow_up_query

        if evidence.is_empty:
            markdown = "No evidence was found in the provided documents to answer this question."
            return markdown, markdown_to_blocks(markdown), []

        # Build the final markdown answer (non-streaming).
        prompt = _SECTION_PROMPT.format(question=question)
        response = await self.answer_agent.llm.generate(
            f"{prompt}\n\nContext:\n{self._format_context(evidence, analysis_context)}",
            self.answer_agent.SYSTEM_PROMPT,
            __import__(
                "src.domain.value_objects.token_budget", fromlist=["TokenBudget"]
            ).TokenBudget(max_tokens=2000),
        )
        markdown = (response.content or "").strip()

        blocks = markdown_to_blocks(markdown)
        sources = self._extract_sources(evidence)
        return markdown, blocks, sources

    def _format_context(self, evidence: EvidencePackage, analysis_context: str) -> str:
        parts = []
        for i, chunk in enumerate(evidence.chunks):
            name = chunk.metadata.get("doc_name", "unknown")
            parts.append(f"[{i}] {name} p.{chunk.page}: {chunk.text}")
        if analysis_context:
            parts.append(f"\n=== ANALYST FINDINGS ===\n{analysis_context}")
        return "\n\n".join(parts)

    @staticmethod
    def _extract_sources(evidence: EvidencePackage) -> list[dict]:
        seen: set[tuple[str, int]] = set()
        sources: list[dict] = []
        for chunk in evidence.chunks:
            key = (str(chunk.document_id), chunk.page)
            if key in seen:
                continue
            seen.add(key)
            sources.append(
                {
                    "doc_id": str(chunk.document_id),
                    "doc_name": chunk.metadata.get("doc_name", "unknown"),
                    "page": chunk.page,
                }
            )
        return sources
