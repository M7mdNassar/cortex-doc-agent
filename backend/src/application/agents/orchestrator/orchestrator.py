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

# Expanded to cover common variants: "hi there", "hello everyone",
# "thanks a lot", "good morning", etc. The optional "there/all/everyone"
# suffix is the only trailing word we allow — real questions like
# "hello world, explain..." still hit RAG.
_CHITCHAT_PATTERN = re.compile(
    r"^(?:hi|hello|hey|greetings|howdy|yo|sup|"
    r"good\s*(?:morning|afternoon|evening|day)|"
    r"what(?:'?s|\s+is)\s+up|how\s+are\s+you|how(?:'?s|\s+is)\s+it\s+going|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|"
    r"thanks(?:\s+(?:a\s+lot|so\s+much|very\s+much))?|"
    r"thank\s+you(?:\s+(?:so\s+much|very\s+much))?|"
    r"bye|goodbye|see\s+you|cheers)"
    r"(?:\s+(?:there|all|everyone))?"
    r"[\s!?.,]*$",
    re.IGNORECASE,
)

# Narrow set of phrases that mean "the query itself is unfixable".
# Bare substrings like "fail"/"cannot" were matching legitimate missing_info
# ("the failure rate of model B") and short-circuiting the loop (C2).
_STOP_PHRASES: tuple[str, ...] = (
    "no documents",
    "no document found",
    "no evidence",
)
_STOP_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(rf"\b{re.escape(p)}\b", re.IGNORECASE) for p in _STOP_PHRASES
)


def _is_stop_phrase(text: str) -> bool:
    return any(p.search(text) for p in _STOP_PATTERNS)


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
        history = await self._load_history(conversation_id)
        available_docs = await self._get_available_docs()

        rewritten = await self.rewriter.rewrite(
            question, available_docs=available_docs, history=history
        )

        cache_key = self._compute_cache_key(
            rewritten.resolved_question, available_docs, rewritten.filters
        )

        if self.cache:
            try:
                cached = await self.cache.get(cache_key)
            except Exception as e:
                # Cache is best-effort — Redis blips must never fail the stream.
                logger.warning(f"Cache lookup failed, continuing without cache: {e}")
                cached = None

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
        # Never leak per-session fields into the cache.
        meta_data.pop("conversation_id", None)

        try:
            await self.cache.set(
                cache_key,
                {"events": content_events, "metadata": meta_data},
                ttl=_CACHE_TTL_SECONDS,
            )
            logger.info(f"💾 Cached answer for: {rewritten.resolved_question}")
        except Exception as e:
            # Cached write failure must not surface after a successful stream.
            logger.warning(f"Cache write failed, answer served uncached: {e}")

    # ------------------------------------------------------------------ #
    # Fast-path                                                          #
    # ------------------------------------------------------------------ #

    def _is_chitchat(self, question: str) -> bool:
        stripped = question.strip()
        # Sanity guard — very long inputs are never chit-chat even if they
        # start with "hi". Prevents "Hi, could you compare A and B..." from
        # bypassing RAG.
        if len(stripped) > 60:
            return False
        return bool(_CHITCHAT_PATTERN.match(stripped))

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
        with meaningful `missing_info` MUST be allowed to loop again.
        """
        if analysis.follow_up_query:
            return analysis.follow_up_query

        missing = (analysis.missing_info or "").strip()
        if not missing:
            return ""

        if _is_stop_phrase(missing):
            return ""

        return f"{question} {missing}"

    # ------------------------------------------------------------------ #
    # Metadata / citations                                               #
    # ------------------------------------------------------------------ #

    def _build_citations(
        self,
        evidence: EvidencePackage,
        cited_pairs: set[tuple[str, int]] | None = None,
    ) -> list[Citation]:
        """Construct citations for the metadata event.

        M7: when ``cited_pairs`` is provided, only chunks whose (doc, page)
        was actually cited in the final answer are surfaced. This matches
        what the user sees in the answer text — no "here are 5 sources"
        when only one was cited.
        """
        if evidence.is_empty:
            return []
        if not cited_pairs:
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
            if self.verifier.chunk_was_cited(chunk, cited_pairs)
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
    def _compute_cache_key(
        cls,
        resolved_question: str,
        available_docs: list[str] | None,
        filters: dict[str, Any] | None = None,
    ) -> str:
        """Cache key = normalized resolved question + doc-set + filters.

        Filters MUST be part of the key: two identical questions can produce
        different answers depending on `doc_names`, `page`, `access_tags`, etc.
        Omitting them (C4 root cause) serves a differently-filtered cached
        answer under a matching-looking question.
        """
        clean = cls._normalize_for_cache(resolved_question)
        doc_hash = hashlib.md5(
            json.dumps(sorted(available_docs or []), separators=(",", ":")).encode()
        ).hexdigest()
        filters_hash = hashlib.md5(
            json.dumps(filters or {}, sort_keys=True, separators=(",", ":"), default=str).encode()
        ).hexdigest()
        payload = f"{clean}|{doc_hash}|{filters_hash}"
        return f"chat:{hashlib.md5(payload.encode()).hexdigest()}"

    async def _replay_from_cache(
        self,
        cached: dict[str, Any],
        conversation_id: str,
        question: str,
    ) -> AsyncGenerator[str, None]:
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
                        "message": f"Refining search query to: '{current_query}'...",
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

        yield self._sse("state", {"state": "answering"})

        async for chunk in self._stream_answer(
            resolved_question,
            evidence,
            analysis_context,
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

        # M7: derive citations from the FINAL (verified) answer. Chunks whose
        # (doc, page) is not cited do not appear in the metadata — no more
        # "5 sources" alongside a one-sentence answer.
        cited_pairs = self.verifier.extract_cited_pairs(final_answer)
        citations = self._build_citations(evidence, cited_pairs)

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
