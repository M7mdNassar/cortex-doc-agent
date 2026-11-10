import re
from typing import Any

from src.domain.ports.tool import Tool


class TableExtractor(Tool):
    @property
    def name(self) -> str:
        return "table_extractor"

    @property
    def description(self) -> str:
        return "Extracts raw markdown or HTML tables from the provided context. You MUST use this tool if the user asks for a table."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    async def execute(self, **kwargs: Any) -> str:
        context = kwargs.get("context", "")

        # 1. Try finding Markdown tables
        md_tables = re.findall(r"(\|.*\|(?:\n\|.*\|)+)", context)
        if md_tables:
            return "\n\n---\n\n".join(md_tables)

        # 2. Try finding HTML tables
        html_tables = re.findall(r"(<table>.*?</table>)", context, re.DOTALL | re.IGNORECASE)
        if html_tables:
            return "\n\n---\n\n".join(html_tables)

        # The LLM will format it into a table itself based on the user's prompt.
        return (
            f"No structured tables found. Here is the raw context to format manually:\n\n{context}"
        )
