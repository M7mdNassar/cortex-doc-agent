from collections.abc import AsyncGenerator
from typing import Any

import structlog

from src.domain.ports.llm import LLMClient, LLMResponse
from src.domain.value_objects.token_budget import TokenBudget

from .groq_adapter import GroqAdapter

logger = structlog.get_logger(__name__)


class LLMRouter(LLMClient):
    """Routes LLM requests across multiple models with fallback."""

    def __init__(self) -> None:
        self.providers: list[LLMClient] = [
            GroqAdapter(model="openai/gpt-oss-120b"),
            GroqAdapter(model="openai/gpt-oss-20b"),
            GroqAdapter(model="qwen/qwen3.8-27b"),
        ]

    async def generate(
        self,
        prompt: str,
        system: str,
        budget: TokenBudget,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        last_error: Exception | None = None
        for provider in self.providers:
            try:
                return await provider.generate(
                    prompt,
                    system,
                    budget,
                    tools=tools,
                    tool_choice=tool_choice,
                    json_mode=json_mode,
                )
            except Exception as e:
                logger.warning(f"Provider {getattr(provider, 'model', 'Unknown')} failed: {e}")
                last_error = e
        raise RuntimeError(f"All LLM providers failed. Last error: {last_error}")

    async def stream(
        self, prompt: str, system: str, budget: TokenBudget
    ) -> AsyncGenerator[str, None]:
        # ... (keep existing stream logic unchanged) ...
        last_error: Exception | None = None
        for provider in self.providers:
            gen = provider.stream(prompt, system, budget)
            try:
                first = await anext(gen)
            except StopAsyncIteration:
                last_error = RuntimeError("Provider returned empty stream")
                continue
            except Exception as e:
                last_error = e
                continue
            yield first
            async for token in gen:
                yield token
            return
        raise RuntimeError(f"All LLM providers failed to stream. Last error: {last_error}")
