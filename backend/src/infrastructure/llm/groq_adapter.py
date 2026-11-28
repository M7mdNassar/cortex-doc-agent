import json
from collections.abc import AsyncGenerator
from typing import Any

import structlog
from groq import AsyncGroq

from src.core.config import settings
from src.domain.ports.llm import LLMClient, LLMResponse, ToolCall
from src.domain.value_objects.token_budget import TokenBudget

from .retry import async_retry

logger = structlog.get_logger(__name__)


class GroqAdapter(LLMClient):
    def __init__(self, model: str = "openai/gpt-oss-120b") -> None:
        self.client = AsyncGroq(api_key=settings.GROQ_API_KEY)
        self.model = model

    @async_retry(max_attempts=2, base_delay=1.0)
    async def _call(self, **kwargs: Any) -> Any:
        """Retryable I/O. Response parsing must stay outside this method."""
        return await self.client.chat.completions.create(**kwargs)

    async def generate(
        self,
        prompt: str,
        system: str,
        budget: TokenBudget,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "model": self.model,
            "temperature": 0.1,
            "max_tokens": budget.remaining,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice or "auto"

        response = await self._call(**kwargs)
        msg = response.choices[0].message

        # Parse OUTSIDE the retry — malformed JSON from the LLM must not
        # trigger a live API retry (H3 root cause).
        tool_calls: list[ToolCall] = []
        if msg.tool_calls:
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError as e:
                    logger.warning(
                        "Malformed tool arguments for %s: %s. "
                        "Using empty args; the tool will surface its own error.",
                        tc.function.name,
                        e,
                    )
                    args = {}
                tool_calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))

        return LLMResponse(content=msg.content, tool_calls=tool_calls)

    async def stream(
        self, prompt: str, system: str, budget: TokenBudget
    ) -> AsyncGenerator[str, None]:
        stream = await self.client.chat.completions.create(
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            model=self.model,
            temperature=0.1,
            max_tokens=budget.remaining,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
