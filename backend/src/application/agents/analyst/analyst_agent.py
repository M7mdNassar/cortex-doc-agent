from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import structlog

from src.application.tools.registry import ToolRegistry
from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.llm import LLMClient
from src.domain.value_objects.token_budget import TokenBudget

logger = structlog.get_logger(__name__)

_EVIDENCE_AWARE_TOOLS = frozenset({"document_comparison", "table_extractor", "data_analysis"})


@dataclass
class AnalysisResult:
    has_enough_evidence: bool
    missing_info: str
    follow_up_query: str = ""
    accumulated_context: str = ""
    used_tools: list[str] = field(default_factory=list)


class AnalystAgent:
    def __init__(self, llm: LLMClient, registry: ToolRegistry):
        self.llm = llm
        self.registry = registry

    async def analyze(
        self,
        question: str,
        evidence: EvidencePackage,
        on_tool_call: Callable[[str], Awaitable[None]] | None = None,
    ) -> AnalysisResult:
        if evidence.is_empty:
            # M5: return empty follow_up_query so the Orchestrator falls
            # through to missing_info — which matches _STOP_PHRASES and
            # terminates the feedback loop instead of re-running the same
            # empty retrieval N times.
            return AnalysisResult(
                has_enough_evidence=False,
                missing_info="No documents found.",
                follow_up_query="",
            )

        context = self._build_context(evidence)
        tools = self._build_tools_schema()
        system = self._build_system_prompt()

        prompt = f"Question: {question}\n\nContext:\n{context}"
        accumulated_context = ""
        used_tools: list[str] = []

        for iteration in range(3):
            budget = TokenBudget(max_tokens=1000)
            try:
                response = await self.llm.generate(
                    prompt, system, budget, tools=tools, tool_choice="auto"
                )

                if not response.tool_calls:
                    logger.warning("Analyst returned no tool calls. Breaking loop.")
                    break

                call = response.tool_calls[0]
                logger.info(f"Analyst called native tool: {call.name}")

                if call.name == "finish":
                    args = call.arguments or {}
                    return AnalysisResult(
                        has_enough_evidence=bool(args.get("has_enough_evidence", False)),
                        missing_info=str(args.get("missing_info") or ""),
                        follow_up_query=str(args.get("follow_up_query") or ""),
                        accumulated_context=accumulated_context,
                        used_tools=used_tools,
                    )

                tool = self.registry.get(call.name)
                if tool:
                    if on_tool_call:
                        await on_tool_call(call.name)

                    params = call.arguments or {}
                    params["context"] = context
                    if call.name in _EVIDENCE_AWARE_TOOLS:
                        params["evidence"] = evidence

                    tool_result = await tool.execute(**params)
                    result_str = f"\n[Tool Result - {call.name}]: {tool_result}\n"

                    prompt += result_str
                    accumulated_context += result_str
                    used_tools.append(call.name)
                else:
                    prompt += f"\n\nError: Tool '{call.name}' not found."

            except Exception as e:
                logger.exception(f"Analyst loop failed on iteration {iteration}: {e}")
                break

        return AnalysisResult(
            has_enough_evidence=False,
            missing_info="",
            follow_up_query="",
            accumulated_context=accumulated_context,
            used_tools=used_tools,
        )

    def _build_context(self, evidence: EvidencePackage) -> str:
        context = ""
        for i, chunk in enumerate(evidence.chunks):
            doc_name = chunk.metadata.get("doc_name", "Unknown Document")
            is_table = chunk.metadata.get("is_table", False)
            marker = " [TABLE]" if is_table else ""
            context += f"[{i}] Document: {doc_name} | Page: {chunk.page}{marker}: {chunk.text}\n\n"
        return context

    def _build_tools_schema(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        for tool in self.registry.tools:
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters_schema,
                    },
                }
            )

        tools.append(
            {
                "type": "function",
                "function": {
                    "name": "finish",
                    "description": (
                        "Call this when you have gathered enough evidence to answer, "
                        "or if you determine it is impossible."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "has_enough_evidence": {
                                "type": "boolean",
                                "description": "True if you are ready to answer.",
                            },
                            "missing_info": {
                                "type": "string",
                                "description": (
                                    "What is missing if you cannot answer. "
                                    "MUST pass an empty string '' if none."
                                ),
                            },
                            "follow_up_query": {
                                "type": "string",
                                "description": (
                                    "A NEW search query if you need more info. "
                                    "MUST pass an empty string '' if none."
                                ),
                            },
                        },
                        "required": [
                            "has_enough_evidence",
                            "missing_info",
                            "follow_up_query",
                        ],
                    },
                },
            }
        )
        return tools

    def _build_system_prompt(self) -> str:
        return """You are an expert research analyst.
        Evaluate the context and use the provided tools to answer the user's question.

        CRITICAL RULES:
        1. CALCULATOR: Use this ONLY for basic math on 1 to 3 explicitly stated numbers.
        2. DATA ANALYSIS: Use this for statistics on a TABLE, a COLUMN, or 5+ numbers. If the user asks for standard deviation, mean, max, or min on a table, you MUST call `data_analysis`.
        3. TABLE EXTRACTOR: If the user explicitly asks for a table, you MUST call `table_extractor` on your FIRST turn.
        4. DOCUMENT COMPARISON: Use this if the user asks to compare multiple documents.
        5. MULTI-HOP REASONING: If you need facts from TWO different places, set `has_enough_evidence: false` and provide a `follow_up_query` for the missing fact.
        6. **DO NOT DO MATH IN YOUR HEAD.** If you are dealing with more than 3 numbers, or need to calculate standard deviation, variance, or percentiles, you MUST use the `data_analysis` tool. Do not attempt to calculate statistics manually.
        7. When you have the full answer, call "finish". Do NOT write the final answer yourself. The Answer Agent handles that.
        8. CRITICAL: For the "finish" tool, pass empty strings "" for "missing_info" and "follow_up_query" if you have enough evidence.
        """
