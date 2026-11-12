import json

from src.domain.ports.tool import Tool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def get_available_tools_prompt(self) -> str:
        """Format tools as a JSON-schema prompt for the Analyst LLM.

        Uses json.dumps so the schema is valid JSON that the LLM has been
        heavily trained to understand — far more reliable than Python repr.
        """
        lines: list[str] = ["Available Tools:"]
        for tool in self._tools.values():
            schema = json.dumps(tool.parameters_schema, separators=(",", ":"))
            lines.append(f"- {tool.name}: {tool.description}")
            lines.append(f"  Parameters (JSON Schema): {schema}")
        return "\n".join(lines)
