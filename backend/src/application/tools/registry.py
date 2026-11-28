import json

from src.domain.ports.tool import Tool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    @property
    def tools(self) -> tuple[Tool, ...]:
        """Public, immutable view of all registered tools.

        Prefer this over reaching into `_tools` from application code —
        keeps the registry free to change its internal storage later.
        """
        return tuple(self._tools.values())

    def get_available_tools_prompt(self) -> str:
        lines: list[str] = ["Available Tools:"]
        for tool in self.tools:
            schema = json.dumps(tool.parameters_schema, separators=(",", ":"))
            lines.append(f"- {tool.name}: {tool.description}")
            lines.append(f"  Parameters (JSON Schema): {schema}")
        return "\n".join(lines)
