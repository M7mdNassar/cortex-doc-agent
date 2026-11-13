import json
import re
from typing import Any

import structlog

from src.domain.ports.llm import LLMClient
from src.domain.value_objects.filters import sanitize_filters
from src.domain.value_objects.rewritten_query import RewrittenQuery
from src.domain.value_objects.token_budget import TokenBudget

logger = structlog.get_logger(__name__)

_FILENAME_PATTERN = re.compile(r"[\w\-.]+\.(?:pdf|docx|txt|md)\b", re.IGNORECASE)


class QueryRewriter:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def rewrite(
        self,
        query: str,
        available_docs: list[str] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> RewrittenQuery:
        system = self._build_system_prompt(available_docs, history)
        prompt = f"Question: {query}"
        budget = TokenBudget(max_tokens=500)

        try:
            response_obj = await self.llm.generate(prompt, system, budget, json_mode=True)
            response = response_obj.content
            if not response or not response.strip():
                raise ValueError("Empty LLM response")

            data = self._parse_json_response(response)

            rewritten_text = str(data.get("query", "")).strip() or query
            resolved_text = str(data.get("resolved_question", "")).strip() or query

            filters = sanitize_filters(data.get("filters", {}))
            filters = self._apply_fallback_filters(query, filters, available_docs)

            return RewrittenQuery(
                query=rewritten_text,
                resolved_question=resolved_text,
                filters=filters,
            )

        except Exception as e:
            logger.warning(f"Query rewrite failed: {e}. Using original.")
            filters = self._apply_fallback_filters(query, {}, available_docs)
            return RewrittenQuery(query=query, resolved_question=query, filters=filters)

    def _build_system_prompt(
        self,
        available_docs: list[str] | None,
        history: list[dict[str, str]] | None,
    ) -> str:
        docs_hint = ""
        if available_docs:
            docs_hint = (
                "\n\nThe following documents exist in the system. "
                "If the user mentions one or more (even generally, like "
                "'the ML papers' or 'my CV'), you MUST map them to the "
                "exact filenames and set filters.doc_names:\n"
                + "\n".join(f"- {name}" for name in available_docs)
            )

        history_block = ""
        if history:
            history_block = (
                "\n\n=== PREVIOUS CONVERSATION ===\n"
                + "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history[-4:])
                + "\n=== END ===\n"
            )

        return f"""You are a search query optimizer for a document Q&A system.

Your job: turn the user's question into a clean vector-search query plus
optional structured filters.

=== Output Keys ===
- "query": Semantic search keywords ONLY (e.g., "macro-F1 score"). Remove stopwords.
- "resolved_question": The full, standalone question with all pronouns resolved. (e.g., "What is the macro-F1 score of the model in paper2_ml.pdf?")
- "filters":
  - "doc_names"   (list of strings) : exact filenames, e.g. ["a.pdf", "b.pdf"]
  - "doc_name"    (string)          : single filename, e.g. "report.pdf"
  - "page"        (integer)         : page number, e.g. 5
  - "doc_id"      (string)          : exact document ID

=== Rules ===
1. If the user's question is vague (e.g., "What about the second one?"), use the PREVIOUS CONVERSATION to build a standalone "resolved_question".
2. If the user mentions document categories (e.g., "the ML papers", "my CV", "financial statements"), map them to the exact filenames in the system list and set filters.doc_names.
3. Leave filters as an empty object {{}} if there are no explicit constraints.
4. Output ONLY the JSON object. No markdown, no backticks, no explanation.

=== Examples ===
User: "What is the accuracy in report.pdf?"
Output: {{"query": "accuracy", "resolved_question": "What is the accuracy in report.pdf?", "filters": {{"doc_name": "report.pdf"}}}}

User: "Compare the ML papers"
Output: {{"query": "compare metrics", "resolved_question": "Compare the ML papers", "filters": {{"doc_names": ["paper1_ml.pdf", "paper2_ml.pdf"]}}}}{docs_hint}{history_block}
"""

    def _parse_json_response(self, response: str) -> dict[str, Any]:
        match = re.search(r"\{.*\}", response, re.DOTALL)
        clean_json = match.group(0) if match else response.strip()
        raw = json.loads(clean_json)
        if not isinstance(raw, dict):
            raise ValueError(f"Expected JSON object, got {type(raw).__name__}")
        return raw

    def _apply_fallback_filters(
        self,
        query: str,
        filters: dict[str, Any],
        available_docs: list[str] | None,
    ) -> dict[str, Any]:
        explicit_files = list(dict.fromkeys(_FILENAME_PATTERN.findall(query)))
        if not explicit_files:
            return filters

        if available_docs:
            explicit_files = [f for f in explicit_files if f in available_docs]

        if len(explicit_files) >= 2 and "doc_names" not in filters:
            filters["doc_names"] = explicit_files
            logger.info(f"Force-injected doc_names filter: {explicit_files}")
        elif len(explicit_files) == 1 and "doc_name" not in filters:
            filters["doc_name"] = explicit_files[0]
            logger.info(f"Force-injected doc_name filter: {explicit_files[0]}")

        return filters
