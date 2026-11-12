from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..value_objects.token_budget import TokenBudget


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMClient(Protocol):
    async def generate(
            self,
            prompt: str,
            system: str,
            budget: TokenBudget,
            tools: list[dict[str, Any]] | None = None,
            tool_choice: str | None = None,
            json_mode: bool = False,
    ) -> LLMResponse:
        """Standard completion.

        When tools are provided, the provider MUST use native tool calling.
        """
        ...

    def stream(
            self,
            prompt: str,
            system: str,
            budget: TokenBudget,
    ) -> AsyncGenerator[str, None]:
        """Stream tokens for the Answer Agent."""
        ...
