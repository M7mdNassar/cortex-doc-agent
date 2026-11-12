from collections.abc import AsyncGenerator

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.llm import LLMClient
from src.domain.value_objects.token_budget import TokenBudget


class AnswerAgent:
    SYSTEM_PROMPT = """You are a helpful, professional AI assistant.
Your task is to answer the user's question based on the provided context.

CRITICAL RULES:
1. GREETINGS: If the user says a greeting (like "hi", "hello", "thanks"), reply politely and directly. Do NOT cite documents for greetings.
2. NO CONTEXT: If no context is provided but the user asks a general question, answer politely that you are ready to help with their documents.
3. RAG MODE: If context is provided, you MUST answer using ONLY the context.
4. CALCULATIONS: State math using simple plain text (e.g., "(3.21 / 4.0) * 100 = 80.25%"). DO NOT use LaTeX (no \\frac, no $$).
5. TOOLS: DO NOT mention internal tool names (like "calculator"). Just state the facts naturally.
6. CITATIONS: Cite INLINE, immediately after each factual claim, using the EXACT format [doc_name, p. page_number].
   Example: "BERT-base achieved 92.5% accuracy [paper.pdf, p. 4], outperforming GPT-3 by 3.2 points [analysis.pdf, p. 12]."
   Do NOT put citations in a footer, and do NOT bundle multiple sources at the end.
7. PARTIAL ANSWERS: If the context contains SOME relevant information, answer with what IS available. Do NOT refuse.
8. HALLUCINATION: Only say "I don't have enough information." if the context is entirely unrelated to the question.
"""

    MAX_CONTEXT_CHARS = 80_000

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def _build_prompt(
        self, question: str, evidence: EvidencePackage, analysis_context: str
    ) -> str:
        context = ""

        # Build doc_id → doc_name lookup for table attribution
        doc_names: dict[str, str] = {}
        for chunk in evidence.chunks:
            doc_names[str(chunk.document_id)] = chunk.metadata.get(
                "doc_name", "Unknown Document"
            )

        if evidence and evidence.chunks:
            for i, chunk in enumerate(evidence.chunks):
                doc_name = chunk.metadata.get("doc_name", "Unknown Document")
                entry = (
                    f"Document Name: {doc_name} | Page: {chunk.page}\n"
                    f"Text: {chunk.text}\n\n"
                )

                if i == 0 and len(entry) > self.MAX_CONTEXT_CHARS:
                    entry = entry[: self.MAX_CONTEXT_CHARS] + "\n[... truncated ...]\n"
                elif i > 0 and len(context) + len(entry) > self.MAX_CONTEXT_CHARS:
                    break

                context += entry

        # Structured tables (from Table Extractor) — only include if not
        # already fully represented by the chunk text.
        if evidence.tables:
            tables_section = "\n=== STRUCTURED TABLES ===\n"
            for t in evidence.tables:
                name = doc_names.get(str(t.document_id), "Unknown Document")
                tables_section += (
                    f"[Table from {name} {t.page_range}]\n{t.markdown_content}\n\n"
                )
            remaining = self.MAX_CONTEXT_CHARS - len(context)
            if len(tables_section) < remaining:
                context += tables_section

        if analysis_context:
            remaining = max(0, self.MAX_CONTEXT_CHARS - len(context))
            if remaining > 200:
                context += f"\n=== ANALYST TOOL FINDINGS ===\n{analysis_context[:remaining]}\n"

        if not context.strip():
            return f"Question: {question}"

        return f"Context:\n{context}\nQuestion: {question}"

    async def generate(
        self, question: str, evidence: EvidencePackage, analysis_context: str = ""
    ) -> str:
        prompt = self._build_prompt(question, evidence, analysis_context)
        budget = TokenBudget(max_tokens=2000)
        return await self.llm.generate(prompt, self.SYSTEM_PROMPT, budget)

    async def stream(
        self, question: str, evidence: EvidencePackage, analysis_context: str = ""
    ) -> AsyncGenerator[str, None]:
        prompt = self._build_prompt(question, evidence, analysis_context)
        budget = TokenBudget(max_tokens=2000)
        async for token in self.llm.stream(prompt, self.SYSTEM_PROMPT, budget):
            yield token
