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
            self, question: str, evidence: EvidencePackage
    ) -> AnalysisResult:
        if evidence.is_empty:
            return AnalysisResult(False, "No documents found.", follow_up_query=question)

        context = ""
        for i, chunk in enumerate(evidence.chunks):
            doc_name = chunk.metadata.get("doc_name", "Unknown Document")
            is_table = chunk.metadata.get("is_table", False)
            marker = " [TABLE]" if is_table else ""
            context += f"[{i}] Document: {doc_name} | Page: {chunk.page}{marker}: {chunk.text}\n\n"

        # 1. Build Native Tools
        tools = []
        for tool in self.registry._tools.values():
            tools.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters_schema,
                }
            })

        # 2. Add the "finish" tool (Fixed schema to prevent null errors)
        tools.append({
            "type": "function",
            "function": {
                "name": "finish",
                "description": "Call this when you have gathered enough evidence to answer, or if you determine it is impossible.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "has_enough_evidence": {
                            "type": "boolean",
                            "description": "True if you are ready to answer."
                        },
                        "missing_info": {
                            "type": "string",
                            "description": "What is missing if you cannot answer. MUST pass an empty string '' if none."
                        },
                        "follow_up_query": {
                            "type": "string",
                            "description": "A new search query if you need more info. MUST pass an empty string '' if none."
                        }
                    },
                    "required": ["has_enough_evidence", "missing_info", "follow_up_query"]
                }
            }
        })

        # Updated prompt to enforce empty strings and optimize API quota
        system = """You are an expert research analyst. 
Evaluate the context and use the provided tools to answer the user's question.

Rules:
1. If the user asks for a calculation (percentage, average, difference), call "calculator".
2. If the user asks for a table, call "table_extractor".
3. If the user asks to compare, call "document_comparison".
4. If the user asks for statistics, call "data_analysis".
5. IMPORTANT: Group multiple calculations into a SINGLE tool call to save time. For example, if asked for average and range, use one calculator call with a multi-expression string: "avg = (a+b)/2; range = a-b".
6. When you have the answer, call "finish". Do NOT write the final answer yourself. The Answer Agent handles that.
7. CRITICAL: For the "finish" tool, if you have enough evidence, you MUST pass empty strings "" for "missing_info" and "follow_up_query". NEVER pass null.
"""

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
                    # Safe fallback in case the model still passes null despite instructions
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
