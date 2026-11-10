import json
import re

import structlog

from src.domain.ports.llm import LLMClient
from src.domain.value_objects.rewritten_query import RewrittenQuery
from src.domain.value_objects.token_budget import TokenBudget

logger = structlog.get_logger(__name__)


class QueryRewriter:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def rewrite(self, query: str) -> RewrittenQuery:
        system = """You are a search query optimizer.
Rewrite the user's question to be optimal for vector search.
Output ONLY a JSON object with the exact keys:
{
  "query": "rewritten query string",
  "filters": {}
}
Do not include markdown or explanations."""

        prompt = f"Question: {query}"
        budget = TokenBudget(max_tokens=500)

        try:
            response = await self.llm.generate(prompt, system, budget)

            if not response or not response.strip():
                raise ValueError("Empty LLM response")

            match = re.search(r"\{.*\}", response, re.DOTALL)
            clean_json = match.group(0) if match else response.strip()

            data = json.loads(clean_json)
            return RewrittenQuery(query=data.get("query", query), filters=data.get("filters", {}))
        except Exception as e:
            logger.warning(f"Query rewrite failed: {e}. Using original.")
            return RewrittenQuery(query=query, filters={})
