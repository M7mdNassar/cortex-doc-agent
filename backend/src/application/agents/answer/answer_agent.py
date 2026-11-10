from collections.abc import AsyncGenerator

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.llm import LLMClient
from src.domain.value_objects.token_budget import TokenBudget


class AnswerAgent:
    SYSTEM_PROMPT = """You are a helpful, professional assistant.
Answer the question using ONLY the provided context and the Analyst's Tool Findings.

CRITICAL RULES:
1. If the user says a greeting (like "hi", "hello"), reply politely. Do NOT cite documents for greetings.
2. If the question requires a calculation, state the math using simple plain text (e.g., "(3.21 / 4.0) * 100 = 80.25%"). DO NOT use LaTeX or complex formatting (no \\frac, no \\times, no $$).
3. DO NOT mention internal tool names (like "calculator" or "tool result"). Just state the facts naturally.
4. You MUST cite your sources using the EXACT format: [doc_name, p. page_number]
5. ALWAYS put the citation on a NEW LINE at the end of your answer.
6. Do NOT put spaces inside the brackets.
7. If the context does not contain the answer, say exactly: "I don't have enough information."
"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def _build_prompt(self, question: str, evidence: EvidencePackage, analysis_context: str) -> str:
        context = ""
        for chunk in evidence.chunks:
            doc_name = chunk.metadata.get("doc_name", "Unknown Document")
            context += f"Document Name: {doc_name} | Page: {chunk.page}\nText: {chunk.text}\n\n"

        if analysis_context:
            context += f"\n=== ANALYST TOOL FINDINGS ===\n{analysis_context}\n"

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
