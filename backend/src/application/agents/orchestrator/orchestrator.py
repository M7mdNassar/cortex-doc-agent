import hashlib
import json
import re
import string
import uuid
from collections.abc import AsyncGenerator
from enum import Enum
from typing import Any

import structlog

from src.application.agents.analyst.analyst_agent import AnalystAgent
from src.application.agents.answer.answer_agent import AnswerAgent
from src.application.agents.retriever.query_rewriter import QueryRewriter
from src.application.agents.retriever.retriever_agent import RetrieverAgent
from src.application.citations.verifier import CitationVerifier
from src.domain.entities.citation import Citation
from src.domain.entities.conversation import Conversation
from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.cache import ExactCache
from src.domain.ports.conversation_repository import ConversationRepository
from src.domain.ports.document_repository import DocumentRepository

logger = structlog.get_logger(__name__)

_CHITCHAT_PATTERN = re.compile(
    r"^(hi|hello|hey|greetings|good\s*(morning|afternoon|evening)|"
    r"what('?s|\s+is)\s+up|how\s+are\s+you|how('?s|\s+is)\s+it\s+going|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|thanks|thank\s+you|bye|goodbye)"
    r"[\s!?.,]*$",
    re.IGNORECASE,
)


class Orchestrator:
    def __init__(
            self,
            rewriter: QueryRewriter,
            retriever: RetrieverAgent,
            analyst: AnalystAgent,
            answer_agent: AnswerAgent,
            verifier: CitationVerifier,
            doc_repo: DocumentRepository | None = None,
            conv_repo: ConversationRepository | None = None,
            cache: ExactCache | None = None,  # <-- NEW
    ):
        self.rewriter = rewriter
        self.retriever = retriever
        self.analyst = analyst
        self.answer_agent = answer_agent
        self.verifier = verifier
        self.doc_repo = doc_repo
        self.conv_repo = conv_repo
        self.cache = cache

    def _is_chitchat(self, question: str) -> bool:
        return bool(_CHITCHAT_PATTERN.match(question.strip()))

    async def _get_available_docs(self) -> list[str] | None:
        if self.doc_repo is None:
            return None
        try:
            docs = await self.doc_repo.list_all()
            names = [d.name for d in docs if d.name]
            return names or None
        except Exception as e:
            logger.warning(f"Could not fetch available documents: {e}")
            return None

    async def _load_history(self, conversation_id: str | None) -> list[dict[str, str]]:
        if not conversation_id or not self.conv_repo:
            return []
        try:
            conv = await self.conv_repo.get(conversation_id)
            if not conv:
                return []
            return [{"role": m.role, "content": m.content} for m in conv.messages[-8:]]
        except Exception as e:
            logger.warning(f"Failed to load conversation: {e}")
            return []

    async def _save_turn(self, conversation_id: str, user_msg: str, assistant_msg: str) -> None:
        if not self.conv_repo:
            return
        try:
            conv = await self.conv_repo.get(conversation_id)
            if conv is None:
                conv = Conversation(id=conversation_id, user_id="default")
            conv.add_message("user", user_msg)
            conv.add_message("assistant", assistant_msg)
            await self.conv_repo.save(conv)
        except Exception as e:
            logger.warning(f"Failed to persist conversation turn: {e}")

    @staticmethod
    def _sse(event: str, data: dict[str, Any]) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    def _build_followup_query(self, question: str, analysis: Any) -> str:
        if analysis.used_tools:
            return ""

        if analysis.follow_up_query:
            return analysis.follow_up_query
        if analysis.missing_info and "fail" not in analysis.missing_info.lower():
            return f"{question} {analysis.missing_info}"
        return ""

    def _build_citations(self, evidence: EvidencePackage) -> list[Citation]:
        if evidence.is_empty:
            return []
        return [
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

    def _build_metadata(
            self,
            conversation_id: str,
            citations: list[Citation],
            tools_used: set[str],
            evidence_count: int,
    ) -> dict[str, Any]:
        return {
            "conversation_id": conversation_id,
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
            "tools_used": list(tools_used),
            "evidence_count": evidence_count,
        }

    async def process_stream(
            self, question: str, conversation_id: str | None = None
    ) -> AsyncGenerator[str, None]:
        if not conversation_id:
            conversation_id = f"conv_{uuid.uuid4().hex}"

        try:
            # 1. Fast-Path (Chitchat)
            if self._is_chitchat(question):
                async for chunk in self._handle_chitchat(question, conversation_id):
                    yield chunk
                return

            # 2. Pre-Flight Context (History + Docs)
            history = await self._load_history(conversation_id)
            available_docs = await self._get_available_docs()

            # 3. Rewrite Query (Resolve Pronouns)
            rewritten = await self.rewriter.rewrite(
                question, available_docs=available_docs, history=history
            )

            # 4. CACHE CHECK
            # We hash the resolved question + the current document list.
            # If a new document is uploaded, the hash changes, invalidating the cache.
            clean_resolved = self._normalize_for_cache(rewritten.resolved_question)
            doc_hash = hashlib.md5(",".join(sorted(available_docs or [])).encode()).hexdigest()
            cache_key = f"chat:{hashlib.md5((clean_resolved + doc_hash).encode()).hexdigest()}"

            if self.cache:
                cached = await self.cache.get(cache_key)
                if cached and "events" in cached:
                    logger.info(f"⚡ Cache hit for: {rewritten.resolved_question}")
                    for event in cached["events"]:
                        yield event
                    return

            # 5. RAG PIPELINE (Cache Miss)
            events_to_cache = []
            async for chunk in self._execute_rag_and_stream(
                    rewritten.resolved_question, rewritten.query, rewritten.filters, conversation_id
            ):
                events_to_cache.append(chunk)
                yield chunk

            # 6. SAVE TO CACHE (Only if successful)
            if self.cache and events_to_cache and "event: metadata" in events_to_cache[-1]:
                logger.info(f"💾 Saving to cache: {rewritten.resolved_question}")
                await self.cache.set(cache_key, {"events": events_to_cache}, ttl=3600)  # 1 hour TTL

        except Exception as e:
            logger.exception("Chat stream failed")
            yield self._sse("error", {"message": str(e), "recoverable": False})
            yield self._sse(
                "metadata",
                self._build_metadata(conversation_id, [], set(), 0),
            )

    async def _execute_rag_and_stream(
            self,
            resolved_question: str,
            current_query: str,
            filters: dict[str, Any],
            conversation_id: str,
    ) -> AsyncGenerator[str, None]:
        yield self._sse("state", {"state": "retrieving"})

        evidence = EvidencePackage()
        analysis_context = ""
        all_used_tools: set[str] = set()

        for loop_count in range(2):
            if loop_count > 0:
                yield self._sse(
                    "feedback",
                    {"loop": loop_count, "message": f"Refining search query to: '{current_query}'..."},
                )
                yield self._sse("state", {"state": "retrieving"})

            evidence = await self.retriever.retrieve(current_query, filters)

            yield self._sse("state", {"state": "analyzing"})

            analysis = await self.analyst.analyze(resolved_question, evidence)

            if analysis.used_tools:
                all_used_tools.update(analysis.used_tools)
            if analysis.accumulated_context:
                analysis_context += analysis.accumulated_context

            if analysis.has_enough_evidence:
                break

            next_query = self._build_followup_query(resolved_question, analysis)
            if not next_query:
                logger.info(f"Analyst inconclusive on loop {loop_count}. Stopping retries.")
                break

            current_query = next_query
            yield self._sse(
                "feedback",
                {
                    "loop": loop_count,
                    "message": f"Evidence insufficient. Missing: '{analysis.missing_info}'. Searching again...",
                },
            )

        citations = self._build_citations(evidence)
        yield self._sse("state", {"state": "answering"})

        async for chunk in self._stream_answer(
                resolved_question, evidence, analysis_context, citations, all_used_tools, conversation_id
        ):
            yield chunk

    async def _handle_chitchat(
            self, question: str, conversation_id: str
    ) -> AsyncGenerator[str, None]:
        logger.info(f"Chit-chat detected: '{question}'. Bypassing RAG.")
        yield self._sse("state", {"state": "answering"})

        full_answer = ""
        async for token in self.answer_agent.stream(question, EvidencePackage(), ""):
            full_answer += token
            yield self._sse("token", {"token": token})

        await self._save_turn(conversation_id, question, full_answer)
        yield self._sse(
            "metadata", self._build_metadata(conversation_id, [], set(), 0)
        )

    async def _stream_answer(
            self,
            question: str,
            evidence: EvidencePackage,
            analysis_context: str,
            citations: list[Citation],
            all_used_tools: set[str],
            conversation_id: str,
    ) -> AsyncGenerator[str, None]:
        full_answer = ""
        if evidence.is_empty:
            full_answer = (
                "I could not find any evidence in the provided documents "
                "to answer this question."
            )
            yield self._sse("token", {"token": full_answer})
        else:
            async for token in self.answer_agent.stream(
                    question, evidence, analysis_context
            ):
                full_answer += token
                yield self._sse("token", {"token": token})

        final_answer = self.verifier.verify_and_fix(full_answer, evidence)
        if final_answer != full_answer:
            if not final_answer.strip():
                final_answer = (
                    "I couldn't produce an answer with verifiable sources. "
                    "Please rephrase your question."
                )
            yield self._sse("correction", {"answer": final_answer})

        await self._save_turn(conversation_id, question, final_answer)

        yield self._sse(
            "metadata",
            self._build_metadata(
                conversation_id, citations, all_used_tools, len(evidence.chunks)
            ),
        )

    def _normalize_for_cache(self, text: str) -> str:
        """Lowercase, remove punctuation, and collapse whitespace for exact caching."""
        # Remove punctuation (!, ?, ., ,)
        text = text.translate(str.maketrans('', '', string.punctuation))
        # Lowercase and collapse multiple spaces
        return " ".join(text.lower().split())

