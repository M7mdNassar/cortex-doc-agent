import json
from collections.abc import AsyncGenerator
from enum import Enum

import structlog

from src.application.agents.analyst.analyst_agent import AnalystAgent
from src.application.agents.answer.answer_agent import AnswerAgent
from src.application.agents.retriever.query_rewriter import QueryRewriter
from src.application.agents.retriever.retriever_agent import RetrieverAgent
from src.application.citations.verifier import CitationVerifier
from src.domain.entities.citation import Citation
from src.domain.entities.evidence import EvidencePackage

logger = structlog.get_logger(__name__)


class State(Enum):
    RECEIVED = "received"
    RETRIEVED = "retrieved"
    ANALYZED = "analyzed"
    ANSWER_READY = "answer_ready"


class Orchestrator:
    def __init__(
        self,
        rewriter: QueryRewriter,
        retriever: RetrieverAgent,
        analyst: AnalystAgent,
        answer_agent: AnswerAgent,
        verifier: CitationVerifier,
    ):
        self.rewriter = rewriter
        self.retriever = retriever
        self.analyst = analyst
        self.answer_agent = answer_agent
        self.verifier = verifier

    async def process(self, question: str) -> dict:
        """Non-streaming version (for testing/fallback)."""
        state = State.RECEIVED
        evidence = EvidencePackage()
        analysis_context = ""
        max_loops = 2
        loop_count = 0
        current_query = question
        filters = {}
        all_used_tools = set()

        while loop_count < max_loops:
            if loop_count == 0:
                rewritten = await self.rewriter.rewrite(question)
                current_query = rewritten.query
                filters = rewritten.filters

            evidence = await self.retriever.retrieve(current_query, filters)
            state = State.RETRIEVED

            analysis = await self.analyst.analyze(question, evidence)
            state = State.ANALYZED

            if analysis.used_tools:
                all_used_tools.update(analysis.used_tools)
            if analysis.accumulated_context:
                analysis_context += analysis.accumulated_context

            if analysis.has_enough_evidence:
                break
            else:
                current_query = analysis.follow_up_query or f"{question} {analysis.missing_info}"
                loop_count += 1

        if evidence.is_empty:
            raw_answer = (
                "I could not find any evidence in the provided documents to answer this question."
            )
            citations = []
        else:
            raw_answer = await self.answer_agent.generate(question, evidence, analysis_context)
            citations = [
                Citation(
                    document_id=chunk.document_id,
                    document_name=chunk.metadata.get("doc_name", "Unknown Document"),
                    chunk_id=chunk.id,
                    page=chunk.page,
                    quote=chunk.text,
                    section=chunk.section,
                )
                for chunk in evidence.chunks
            ]

        state = State.ANSWER_READY
        final_answer = self.verifier.verify_and_fix(raw_answer, evidence)

        return {
            "answer": final_answer,
            "state": state.value,
            "loops": loop_count,
            "citations": [
                {
                    "doc_id": str(c.document_id),
                    "doc_name": c.document_name,
                    "page": c.page,
                    "section": c.section,
                    "chunk_id": str(c.chunk_id),
                    "quote": c.quote,
                }
                for c in citations
            ],
            "tools_used": list(all_used_tools),
            "evidence_count": len(evidence.chunks),
        }

    async def process_stream(self, question: str) -> AsyncGenerator[str, None]:
        """Streams events (states, feedback, tokens, and metadata) to the frontend."""

        def sse_format(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        yield sse_format("state", {"state": "retrieving"})

        evidence = EvidencePackage()
        analysis_context = ""
        max_loops = 2
        loop_count = 0
        current_query = question
        filters = {}
        all_used_tools = set()

        while loop_count < max_loops:
            if loop_count == 0:
                rewritten = await self.rewriter.rewrite(question)
                current_query = rewritten.query
                filters = rewritten.filters
            else:
                yield sse_format(
                    "feedback",
                    {
                        "loop": loop_count,
                        "message": f"Refining search query to: '{current_query}'...",
                    },
                )
                yield sse_format("state", {"state": "retrieving"})

            evidence = await self.retriever.retrieve(current_query, filters)

            yield sse_format("state", {"state": "analyzing"})
            analysis = await self.analyst.analyze(question, evidence)

            if analysis.used_tools:
                all_used_tools.update(analysis.used_tools)
            if analysis.accumulated_context:
                analysis_context += analysis.accumulated_context

            if analysis.has_enough_evidence:
                break
            else:
                current_query = analysis.follow_up_query or f"{question} {analysis.missing_info}"
                yield sse_format(
                    "feedback",
                    {
                        "loop": loop_count,
                        "message": f"Evidence insufficient. Missing: '{analysis.missing_info}'. Searching again...",
                    },
                )
                loop_count += 1

        citations = []
        if not evidence.is_empty:
            citations = [
                Citation(
                    document_id=chunk.document_id,
                    document_name=chunk.metadata.get("doc_name", "Unknown Document"),
                    chunk_id=chunk.id,
                    page=chunk.page,
                    quote=chunk.text,
                    section=chunk.section,
                )
                for chunk in evidence.chunks
            ]

        yield sse_format("state", {"state": "answering"})

        full_answer = ""
        if evidence.is_empty:
            full_answer = (
                "I could not find any evidence in the provided documents to answer this question."
            )
            yield sse_format("token", {"token": full_answer})
        else:
            async for token in self.answer_agent.stream(question, evidence, analysis_context):
                full_answer += token
                yield sse_format("token", {"token": token})

        # Verify citations at the end
        self.verifier.verify_and_fix(full_answer, evidence)

        # Send metadata (citations and tools used)
        yield sse_format(
            "metadata",
            {
                "citations": [
                    {
                        "doc_id": str(c.document_id),
                        "doc_name": c.document_name,
                        "page": c.page,
                        "section": c.section,
                        "chunk_id": str(c.chunk_id),
                        "quote": c.quote,
                    }
                    for c in citations
                ],
                "tools_used": list(all_used_tools),
                "evidence_count": len(evidence.chunks),
            },
        )
