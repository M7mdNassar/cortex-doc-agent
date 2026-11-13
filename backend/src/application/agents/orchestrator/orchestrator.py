import hashlib
import json
import re
import string
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import structlog

from src.application.agents.analyst.analyst_agent import (
    AnalysisResult,
    AnalystAgent,
)
from src.application.agents.answer.answer_agent import AnswerAgent
from src.application.agents.retriever.query_rewriter import QueryRewriter
from src.application.agents.retriever.retriever_agent import RetrieverAgent
from src.application.citations.verifier import CitationVerifier
from src.core.constants import MAX_RETRIEVAL_ROUNDS
from src.domain.entities.citation import Citation
from src.domain.entities.conversation import Conversation
from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.cache import ExactCache
from src.domain.ports.conversation_repository import ConversationRepository
from src.domain.ports.document_repository import DocumentRepository
from src.domain.value_objects.rewritten_query import RewrittenQuery

logger = structlog.get_logger(__name__)

_CHITCHAT_PATTERN = re.compile(
    r"^(hi|hello|hey|greetings|good\s*(morning|afternoon|evening)|"
    r"what('?s|\s+is)\s+up|how\s+are\s+you|how('?s|\s+is)\s+it\s+going|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|thanks|thank\s+you|bye|goodbye)"
    r"[\s!?.,]*$",
    re.IGNORECASE,
)

# Messages that mean "stop retrying — the query itself is unfixable".
_STOP_PHRASES = ("fail", "cannot", "can not", "no document", "no evidence")

_CACHE_TTL_SECONDS = 3600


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
        cache: ExactCache | None = None,
    ):
        self.rewriter = rewriter
        self.retriever = retriever
        self.analyst = analyst
        self.answer_agent = answer_agent
        self.verifier = verifier
        self.doc_repo = doc_repo
        self.conv_repo = conv_repo
        self.cache = cache

    # ------------------------------------------------------------------ #
    # Main entry point                                                   #
    # ------------------------------------------------------------------ #

    async def process_stream(
        self, question: str, conversation_id: str | None = None
    ) -> AsyncGenerator[str, None]:
        if not conversation_id:
            conversation_id = f"conv_{uuid.uuid4().hex}"

        try:
            if self._is_chitchat(question):
                async for chunk in self._handle_chitchat(question, conversation_id):
                    yield chunk
                return

            async for chunk in self._run_rag_with_cache(question, conversation_id):
                yield chunk

        except Exception as e:
            logger.exception("Chat stream failed")
            yield self._sse("error", {"message": str(e), "recoverable": False})
            yield self._sse(
                "metadata",
                self._build_metadata(conversation_id, [], set(), 0),
            )

    # ------------------------------------------------------------------ #
    # RAG + cache pipeline                                               #
    # ------------------------------------------------------------------ #

    async def _run_rag_with_cache(
        self, question: str, conversation_id: str
    ) -> AsyncGenerator[str, None]:
        """Rewrite the question, then serve from cache or run the agents."""
        history = await self._load_history(conversation_id)
        available_docs = await self._get_available_docs()

        rewritten = await self.rewriter.rewrite(
            question, available_docs=available_docs, history=history
        )

        cache_key = self._compute_cache_key(rewritten.resolved_question, available_docs)

        if self.cache:
            cached = await self.cache.get(cache_key)
            if cached and "events" in cached:
                logger.info(f"⚡ Cache hit for: {rewritten.resolved_question}")
                async for chunk in self._replay_from_cache(cached, conversation_id, question):
                    yield chunk
                return

        async for chunk in self._run_and_cache_miss(rewritten, conversation_id, cache_key):
            yield chunk

    async def _run_and_cache_miss(
        self,
        rewritten: RewrittenQuery,
        conversation_id: str,
        cache_key: str,
    ) -> AsyncGenerator[str, None]:
        """Run the agent loop, tee events, and persist the result to cache."""
        content_events: list[str] = []
        metadata_event: str | None = None

        async for chunk in self._execute_rag_and_stream(
            rewritten.resolved_question,
            rewritten.query,
            rewritten.filters,
            conversation_id,
        ):
            yield chunk
            if chunk.startswith("event: metadata"):
                metadata_event = chunk
            else:
                content_events.append(chunk)

        if not (self.cache and metadata_event):
            return

        meta_data = self._parse_sse_payload(metadata_event)
        # Strip per-session fields before caching — conversation_id must
        # never leak across chats via the cache.
        meta_data.pop("conversation_id", None)

        await self.cache.set(
            cache_key,
            {"events": content_events, "metadata": meta_data},
            ttl=_CACHE_TTL_SECONDS,
        )
        logger.info(f"💾 Cached answer for: {rewritten.resolved_question}")

    # ------------------------------------------------------------------ #
    # Fast-path                                                          #
    # ------------------------------------------------------------------ #

    def _is_chitchat(self, question: str) -> bool:
        return bool(_CHITCHAT_PATTERN.match(question.strip()))

    # ------------------------------------------------------------------ #
    # Pre-flight                                                         #
    # ------------------------------------------------------------------ #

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

    # ------------------------------------------------------------------ #
    # SSE helpers                                                        #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _sse(event: str, data: dict[str, Any]) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    @staticmethod
    def _parse_sse_payload(event_chunk: str) -> dict[str, Any]:
        for line in event_chunk.strip().split("\n"):
            if line.startswith("data: "):
                payload = json.loads(line[len("data: ") :])
                if isinstance(payload, dict):
                    return payload
                logger.warning(f"SSE payload is not a JSON object: {type(payload).__name__}")
                return {}
        return {}

    # ------------------------------------------------------------------ #
    # Feedback loop                                                      #
    # ------------------------------------------------------------------ #

    def _build_followup_query(self, question: str, analysis: AnalysisResult) -> str:
        """Return the next retrieval query, or "" to stop looping.

        Tool use is orthogonal to evidence sufficiency: an Analyst that
        called the Calculator and still declares `has_enough_evidence=False`
        with a meaningful `missing_info` MUST be allowed to loop again.
        """
        if analysis.follow_up_query:
            return analysis.follow_up_query

        missing = (analysis.missing_info or "").strip()
        if not missing:
            return ""

        lower = missing.lower()
        if any(phrase in lower for phrase in _STOP_PHRASES):
            return ""

        return f"{question} {missing}"

    # ------------------------------------------------------------------ #
    # Metadata / citations                                               #
    # ------------------------------------------------------------------ #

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

    # ------------------------------------------------------------------ #
    # Cache                                                              #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _normalize_for_cache(text: str) -> str:
        text = text.translate(str.maketrans("", "", string.punctuation))
        return " ".join(text.lower().split())

    @classmethod
    def _compute_cache_key(cls, resolved_question: str, available_docs: list[str] | None) -> str:
        """Cache key = normalized resolved question + hash of the doc set.

        Uploading any document invalidates every cached answer because the
        right answer to a question may change when new evidence exists.
        """
        clean = cls._normalize_for_cache(resolved_question)
        doc_hash = hashlib.md5(",".join(sorted(available_docs or [])).encode()).hexdigest()
        return f"chat:{hashlib.md5((clean + doc_hash).encode()).hexdigest()}"

    async def _replay_from_cache(
        self,
        cached: dict[str, Any],
        conversation_id: str,
        question: str,
    ) -> AsyncGenerator[str, None]:
        """Replay a cached answer for THIS conversation.

        The cached `metadata` payload intentionally omits `conversation_id`
        because that field is per-session. We stamp the current id here so a
        cache hit in a new chat never leaks the original chat's server-side
        identity into the client.
        """
        answer_text = ""

        for event in cached.get("events", []):
            yield event
            if event.startswith("event: token"):
                answer_text += self._parse_sse_payload(event).get("token", "")
            elif event.startswith("event: correction"):
                answer_text = self._parse_sse_payload(event).get("answer", answer_text)

        meta_data: dict[str, Any] = dict(cached.get("metadata", {}))
        meta_data["conversation_id"] = conversation_id
        yield self._sse("metadata", meta_data)

        await self._save_turn(conversation_id, question, answer_text)

    # ------------------------------------------------------------------ #
    # RAG loop                                                           #
    # ------------------------------------------------------------------ #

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

        for loop_count in range(MAX_RETRIEVAL_ROUNDS):
            if loop_count > 0:
                yield self._sse(
                    "feedback",
                    {
                        "loop": loop_count,
                        "message": (f"Refining search query to: '{current_query}'..."),
                    },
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
                    "message": (
                        f"Evidence insufficient. Missing: "
                        f"'{analysis.missing_info}'. Searching again..."
                    ),
                },
            )

        citations = self._build_citations(evidence)
        yield self._sse("state", {"state": "answering"})

        async for chunk in self._stream_answer(
            resolved_question,
            evidence,
            analysis_context,
            citations,
            all_used_tools,
            conversation_id,
        ):
            yield chunk

    # ------------------------------------------------------------------ #
    # Terminal branches                                                  #
    # ------------------------------------------------------------------ #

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
        yield self._sse("metadata", self._build_metadata(conversation_id, [], set(), 0))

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
                "I could not find any evidence in the provided documents to answer this question."
            )
            yield self._sse("token", {"token": full_answer})
        else:
            async for token in self.answer_agent.stream(question, evidence, analysis_context):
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
                conversation_id,
                citations,
                all_used_tools,
                len(evidence.chunks),
            ),
        )
