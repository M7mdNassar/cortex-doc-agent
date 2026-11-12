import re
from typing import Any

import structlog

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.tool import Tool

logger = structlog.get_logger(__name__)


class TableExtractor(Tool):
    MAX_FALLBACK_CHARS = 3000

    @property
    def name(self) -> str:
        return "table_extractor"

    @property
    def description(self) -> str:
        return (
            "Extracts structured tables from the document evidence. "
            "Returns markdown tables. You MUST use this tool if the user "
            "asks for a table."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    async def execute(self, **kwargs: Any) -> str:
        evidence: EvidencePackage | None = kwargs.get("evidence")
        context = kwargs.get("context", "")

        # Preferred: structured tables (from is_table chunks)
        if evidence is not None and evidence.tables:
            # Join multiple tables with a clear separator
            return "\n\n---\n\n".join(t.markdown_content for t in evidence.tables)

        # Fallback: markdown/HTML regex (for .md/.txt where parsers don't
        # emit is_table=True)
        md_tables = re.findall(r"(^\|.*\|\s*(?:\n\|.*\|\s*)+)", context, re.MULTILINE)
        if md_tables:
            # Validate that the table has a separator row (|---|---|)
            valid_tables = []
            for table in md_tables:
                lines = table.strip().split("\n")
                if len(lines) >= 2 and "---" in lines[1]:
                    valid_tables.append(table)

            if valid_tables:
                return "\n\n---\n\n".join(valid_tables)

        html_tables = re.findall(r"(<table[^>]*>.*?</table>)", context, re.DOTALL | re.IGNORECASE)
        if html_tables:
            return "\n\n---\n\n".join(html_tables)

        # If we reach here, we couldn't find a valid table.
        trimmed = context[: self.MAX_FALLBACK_CHARS]
        if len(context) > self.MAX_FALLBACK_CHARS:
            trimmed += "\n\n[... context truncated ...]"

        return f"No structured tables found. Here is the raw context (truncated):\n\n{trimmed}"
