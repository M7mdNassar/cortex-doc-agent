from collections.abc import AsyncGenerator

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.llm import LLMClient
from src.domain.value_objects.token_budget import TokenBudget


class AnswerAgent:
    SYSTEM_PROMPT = """You are a helpful, professional AI assistant.
    Your task is to answer the user's question based on the provided context.

    CRITICAL RULES:
    1. GREETINGS: If the user says a greeting, reply politely. Do NOT cite documents for greetings.
    2. NO CONTEXT: If no context is provided, answer politely that you are ready to help with their documents.
    3. RAG MODE: If context is provided, you MUST answer using ONLY the context.
    4. NO META-TALK: Do NOT say "I cannot execute tools" or "I am a text-based AI". The Analyst has ALREADY run the tools and provided the results in the "ANALYST TOOL FINDINGS" section. Just read those findings and present them.
    5. CALCULATIONS: State math using simple plain text (e.g., "(3.21 / 4.0) * 100 = 80.25%"). DO NOT use LaTeX (no \\frac, no $$).
    6. CITATIONS: Cite INLINE, immediately after each factual claim, using the EXACT format [doc_name, p. page_number].
    7. TABLES: If the user asks for a table, output a valid Markdown table. Always include the header separator row (e.g., `|---|---|`).
    8. CONCISENESS: Answer the specific question directly. Do NOT dump entire tables unless asked.
    9. HALLUCINATION: Only say "I don't have enough information." if the context is entirely unrelated to the question.
    """

    MAX_CONTEXT_CHARS = 80_000

    # Reserved budget for analyst findings. Without this reserve, dense
    # chunks and tables can consume the entire prompt, and _format_analysis
    # would silently drop the section the system prompt promises exists.
    MIN_ANALYSIS_RESERVE = 2_000
    MAX_ANALYSIS_RESERVE = 6_000

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def _build_prompt(self, question: str, evidence: EvidencePackage, analysis_context: str) -> str:
        has_analysis = bool(analysis_context and analysis_context.strip())
        reserved = (
            min(
                max(len(analysis_context), self.MIN_ANALYSIS_RESERVE),
                self.MAX_ANALYSIS_RESERVE,
            )
            if has_analysis
            else 0
        )
        chunk_budget = self.MAX_CONTEXT_CHARS - reserved

        doc_names = self._build_doc_names_map(evidence)
        context = self._format_chunks(evidence, chunk_budget)
        context += self._format_tables(evidence, doc_names, len(context), chunk_budget)
        context += self._format_analysis(analysis_context, len(context))

        if not context.strip():
            return f"Question: {question}"

        return f"Context:\n{context}\nQuestion: {question}"

    def _build_doc_names_map(self, evidence: EvidencePackage) -> dict[str, str]:
        doc_names: dict[str, str] = {}
        for chunk in evidence.chunks:
            doc_names[str(chunk.document_id)] = chunk.metadata.get("doc_name", "Unknown Document")
        return doc_names

    def _format_chunks(self, evidence: EvidencePackage, budget: int) -> str:
        if not evidence or not evidence.chunks:
            return ""

        context = ""
        for i, chunk in enumerate(evidence.chunks):
            doc_name = chunk.metadata.get("doc_name", "Unknown Document")
            entry = f"Document Name: {doc_name} | Page: {chunk.page}\nText: {chunk.text}\n\n"
            if i == 0 and len(entry) > budget:
                entry = entry[:budget] + "\n[... truncated ...]\n"
            elif i > 0 and len(context) + len(entry) > budget:
                break
            context += entry
        return context

    def _format_tables(
        self,
        evidence: EvidencePackage,
        doc_names: dict[str, str],
        current_len: int,
        budget: int,
    ) -> str:
        if not evidence.tables:
            return ""

        tables_section = "\n=== STRUCTURED TABLES ===\n"
        for t in evidence.tables:
            name = doc_names.get(str(t.document_id), "Unknown Document")
            tables_section += f"[Table from {name} {t.page_range}]\n{t.markdown_content}\n\n"

        if current_len + len(tables_section) <= budget:
            return tables_section
        return ""

    def _format_analysis(self, analysis_context: str, current_len: int) -> str:
        """Render analyst findings, truncating if needed — never dropping.

        The system prompt instructs the model to read "ANALYST TOOL FINDINGS".
        If we silently dropped the section (old behavior), the model would
        hallucinate the calculation or claim it cannot run tools.
        """
        if not analysis_context:
            return ""

        remaining = max(0, self.MAX_CONTEXT_CHARS - current_len)
        header = "\n=== ANALYST TOOL FINDINGS ===\n"
        marker = "\n[... analyst findings truncated ...]"

        if remaining <= len(header) + len(marker) + 50:
            # Not enough room for even a meaningful snippet — render a note
            # rather than dropping, so the model knows the section exists.
            return f"{header}[omitted: context budget exhausted]\n"

        body_budget = remaining - len(header) - len(marker)
        body = analysis_context[:body_budget]
        if len(analysis_context) > body_budget:
            body = body.rstrip() + marker
        return f"{header}{body}\n"

    async def generate(
        self, question: str, evidence: EvidencePackage, analysis_context: str = ""
    ) -> str:
        prompt = self._build_prompt(question, evidence, analysis_context)
        budget = TokenBudget(max_tokens=2000)
        response = await self.llm.generate(prompt, self.SYSTEM_PROMPT, budget)
        return response.content or ""

    async def stream(
        self, question: str, evidence: EvidencePackage, analysis_context: str = ""
    ) -> AsyncGenerator[str, None]:
        prompt = self._build_prompt(question, evidence, analysis_context)
        budget = TokenBudget(max_tokens=2000)
        async for token in self.llm.stream(prompt, self.SYSTEM_PROMPT, budget):
            yield token
