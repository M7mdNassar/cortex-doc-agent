import asyncio
from collections.abc import AsyncGenerator
from typing import Any

import structlog

from src.domain.ports.llm import LLMClient, LLMResponse
from src.domain.value_objects.token_budget import TokenBudget

from .groq_adapter import GroqAdapter

logger = structlog.get_logger(__name__)

# 401/403 mean the *provider's credentials* are bad — falling through to
# the next model on the same provider won't help and wastes quota.
_NON_FALLBACK_STATUSES = frozenset({401, 403, 404})


def _is_non_fallback(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(exc, "status", None)
    return isinstance(status, int) and status in _NON_FALLBACK_STATUSES


class LLMRouter(LLMClient):
    """Routes LLM requests across multiple models with fallback.

    Total time is bounded by ``TOTAL_TIMEOUT_S`` so an outage on every
    provider cannot hang a chat turn for minutes.
    """

    TOTAL_TIMEOUT_S: float = 25.0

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
        try:
            async with asyncio.timeout(self.TOTAL_TIMEOUT_S):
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
                        if _is_non_fallback(e):
                            logger.error(
                                "Provider %s failed with non-fallbackable error (likely auth): %s",
                                getattr(provider, "model", "Unknown"),
                                e,
                            )
                            raise
                        logger.warning(
                            "Provider %s failed: %s",
                            getattr(provider, "model", "Unknown"),
                            e,
                        )
                        last_error = e
                        continue
                raise RuntimeError(f"All LLM providers failed. Last error: {last_error}")
        except TimeoutError:
            raise RuntimeError(
                f"LLM cascade exceeded {self.TOTAL_TIMEOUT_S}s. Last error: {last_error}"
            ) from last_error

    async def stream(
        self, prompt: str, system: str, budget: TokenBudget
    ) -> AsyncGenerator[str, None]:
        last_error: Exception | None = None
        for provider in self.providers:
            gen = provider.stream(prompt, system, budget)
            try:
                first = await anext(gen)
            except StopAsyncIteration:
                last_error = RuntimeError("Provider returned empty stream")
                continue
            except Exception as e:
                if _is_non_fallback(e):
                    logger.error(
                        "Provider %s failed with non-fallbackable error: %s",
                        getattr(provider, "model", "Unknown"),
                        e,
                    )
                    raise
                last_error = e
                continue
            yield first
            async for token in gen:
                yield token
            return
        raise RuntimeError(f"All LLM providers failed to stream. Last error: {last_error}")
