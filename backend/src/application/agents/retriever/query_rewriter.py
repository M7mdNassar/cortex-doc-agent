import json
import re

import structlog

from src.domain.ports.llm import LLMClient
from src.domain.value_objects.filters import sanitize_filters
from src.domain.value_objects.rewritten_query import RewrittenQuery
from src.domain.value_objects.token_budget import TokenBudget

logger = structlog.get_logger(__name__)

# Allows dots inside the filename (e.g., "report.2024.final.pdf").
_FILENAME_PATTERN = re.compile(
    r"[\w\-.]+\.(?:pdf|docx|txt|md)\b", re.IGNORECASE
)


class QueryRewriter:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def rewrite(
        self,
        query: str,
        available_docs: list[str] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> RewrittenQuery:
        docs_hint = ""
        if available_docs:
            docs_hint = (
                "\n\nThe following documents exist in the system. "
                "If the user mentions one or more (even partially), set "
                "filters.doc_names to the exact list of names:\n"
                + "\n".join(f"- {name}" for name in available_docs)
            )

        history_block = ""
        if history:
            history_block = (
                "\n\n=== PREVIOUS CONVERSATION ===\n"
                + "\n".join(
                    f"{m['role'].upper()}: {m['content']}" for m in history[-4:]
                )
                + "\n=== END ===\n"
                + "If the user's question contains a pronoun (its, they, them, "
                "this, that) or an ellipsis, resolve it using the conversation "
                "above BEFORE producing the query.\n"
            )

        system = f"""You are a search query optimizer for a document Q&A system.

Your job: turn the user's question into a clean vector-search query plus
optional structured filters.

=== Filter keys you may use ===
- "doc_names"   (list of strings) : exact filenames, e.g. ["a.pdf", "b.pdf"]
                                    (use this when the user compares/mentions
                                     MULTIPLE documents)
- "doc_name"    (string)          : single filename, e.g. "report.pdf"
- "page"        (integer)         : page number, e.g. 5
- "doc_id"      (string)          : exact document ID, e.g. "doc_abc123"
- "access_tags" (list of strings) : permission tags

=== Rules ===
1. "query" must contain ONLY semantic keywords. Remove stopwords like
   "what", "is", "the", "mentioned", "in", "about".
2. If the user names ONE document, set filters.doc_name AND remove that name
   from the query.
3. If the user names MULTIPLE documents (compare, and, vs), set
   filters.doc_names to a LIST of all of them and remove those names
   from the query.
4. If the user mentions a page number ("page 5", "p. 3"), set filters.page
   AND remove it from the query.
5. If the user mentions an access tag, put it in filters.access_tags.
6. Leave filters as an empty object {{}} if there are no explicit constraints.
7. Never invent filter values. Only use what the user actually said.
8. Output ONLY the JSON object. No markdown, no backticks, no explanation.

=== Examples ===
User: "What is the accuracy in report.pdf?"
Output: {{"query": "accuracy", "filters": {{"doc_name": "report.pdf"}}}}

User: "Compare BERT accuracy in a.pdf and b.pdf"
Output: {{"query": "compare BERT accuracy", "filters": {{"doc_names": ["a.pdf", "b.pdf"]}}}}

User: "What does page 5 say about methodology?"
Output: {{"query": "methodology", "filters": {{"page": 5}}}}

User: "Summarize the main findings"
Output: {{"query": "main findings summary", "filters": {{}}}}{docs_hint}{history_block}
"""

        prompt = f"Question: {query}"
        budget = TokenBudget(max_tokens=500)

        try:
            response_obj = await self.llm.generate(
                prompt, system, budget, json_mode=True
            )

            response = response_obj.content
            if not response or not response.strip():
                raise ValueError("Empty LLM response")

            match = re.search(r"\{.*\}", response, re.DOTALL)
            clean_json = match.group(0) if match else response.strip()

            data = json.loads(clean_json)
            rewritten_text = str(data.get("query", "")).strip() or query
            filters = sanitize_filters(data.get("filters", {}))

            # Heuristic fallback — force multi-doc filter if user named files
            explicit_files = list(dict.fromkeys(
                _FILENAME_PATTERN.findall(query)
            ))
            if explicit_files:
                # Validate against available_docs if we have them
                if available_docs:
                    explicit_files = [
                        f for f in explicit_files if f in available_docs
                    ]
                if len(explicit_files) >= 2 and "doc_names" not in filters:
                    filters["doc_names"] = explicit_files
                    logger.info(f"Force-injected doc_names filter: {explicit_files}")
                elif len(explicit_files) == 1 and "doc_name" not in filters:
                    filters["doc_name"] = explicit_files[0]
                    logger.info(f"Force-injected doc_name filter: {explicit_files[0]}")

            return RewrittenQuery(query=rewritten_text, filters=filters)

        except Exception as e:
            logger.warning(f"Query rewrite failed: {e}. Using original.")
            filters: dict = {}
            explicit_files = list(dict.fromkeys(
                _FILENAME_PATTERN.findall(query)
            ))
            if available_docs:
                explicit_files = [f for f in explicit_files if f in available_docs]
            if len(explicit_files) >= 2:
                filters["doc_names"] = explicit_files
            elif len(explicit_files) == 1:
                filters["doc_name"] = explicit_files[0]
            return RewrittenQuery(query=query, filters=filters)
