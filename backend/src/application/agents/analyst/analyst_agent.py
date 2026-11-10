import json
import re
from dataclasses import dataclass, field

import structlog

from src.application.tools.registry import ToolRegistry
from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.llm import LLMClient
from src.domain.value_objects.token_budget import TokenBudget

logger = structlog.get_logger(__name__)


@dataclass
class AnalysisResult:
    has_enough_evidence: bool
    missing_info: str
    follow_up_query: str = ""
    accumulated_context: str = ""
    conflict_detected: bool = False
    used_tools: list[str] = field(default_factory=list)


class AnalystAgent:
    def __init__(self, llm: LLMClient, registry: ToolRegistry):
        self.llm = llm
        self.registry = registry

    async def analyze(self, question: str, evidence: EvidencePackage) -> AnalysisResult:
        if evidence.is_empty:
            return AnalysisResult(False, "No documents found.", follow_up_query=question)

        context = ""
        for i, chunk in enumerate(evidence.chunks):
            doc_name = chunk.metadata.get("doc_name", "Unknown Document")
            context += f"[{i}] Document: {doc_name} | Page: {chunk.page}: {chunk.text}\n\n"
        tools_desc = self.registry.get_available_tools_prompt()

        system = f"""You are an expert research analyst. Evaluate the context and use tools to answer the user's question.
{tools_desc}

CRITICAL RULES:
1. If the user asks for a calculation (percentage, average), you MUST call "calculator". NEVER do math yourself.
2. If the user asks to "extract a table" or asks for "a table", you MUST call "table_extractor".
3. If the user asks to "compare" or "contrast" documents, methodologies, or models, you MUST call "document_comparison".
4. If the user asks to "analyze" or find trends, averages, or statistics, you MUST call "data_analysis".
5. If the context truly lacks the information, finish with has_enough_evidence: false.

Output ONLY a JSON object. No markdown, no explanation.
Schema:
{{
  "action": "string (name of the tool, or 'finish')",
  "parameters": {{ "object (optional, depends on the tool)" }},
  "has_enough_evidence": "boolean (only if action is 'finish')",
  "missing_info": "string (only if action is 'finish' and has_enough_evidence is false)",
  "follow_up_query": "string (only if action is 'finish' and has_enough_evidence is false)"
}}
"""

        prompt = f"Question: {question}\n\nContext:\n{context}"
        accumulated_context = ""
        used_tools = []

        for iteration in range(3):
            budget = TokenBudget(max_tokens=1000)
            try:
                response = await self.llm.generate(prompt, system, budget)

                if not response or not response.strip():
                    raise ValueError("Empty LLM response")

                match = re.search(r"\{.*\}", response, re.DOTALL)
                clean_json = match.group(0) if match else response.strip()
                data = json.loads(clean_json)
                action = data.get("action")

                logger.info(f"Analyst LLM Decision: {action}")

                if action == "finish":
                    return AnalysisResult(
                        has_enough_evidence=data.get("has_enough_evidence", False),
                        missing_info=data.get("missing_info", ""),
                        follow_up_query=data.get("follow_up_query", ""),
                        accumulated_context=accumulated_context,
                        conflict_detected=data.get("conflict_detected", False),
                        used_tools=used_tools,
                    )

                tool = self.registry.get(action)
                if tool:
                    params = data.get("parameters", {})
                    params["context"] = context

                    logger.info(f"Analyst executing tool: {action}")
                    tool_result = await tool.execute(**params)
                    result_str = f"\n[Tool Result - {action}]: {tool_result}\n"
                    prompt += result_str
                    accumulated_context += result_str
                    used_tools.append(action)
                else:
                    prompt += f"\n\nError: Tool '{action}' not found."

            except Exception as e:
                logger.error(f"Analyst loop failed on iteration {iteration}. Error: {e}")
                break

        return AnalysisResult(
            False,
            "Analysis failed to conclude.",
            accumulated_context=accumulated_context,
            used_tools=used_tools,
        )
