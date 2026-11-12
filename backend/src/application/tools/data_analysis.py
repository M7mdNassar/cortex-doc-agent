import re
from typing import Any

import pandas as pd
import structlog

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.tool import Tool

logger = structlog.get_logger(__name__)


class DataAnalysis(Tool):
    """Analyzes tabular data found in the evidence.

    Designed to work from the raw document context: the tool parses
    markdown tables itself, so the LLM doesn't have to invent a JSON
    array of dicts (which it was terrible at).
    """

    MAX_ROWS = 1000

    @property
    def name(self) -> str:
        return "data_analysis"

    @property
    def description(self) -> str:
        return (
            "Analyzes tabular data from the document context. "
            "Automatically extracts markdown tables from the evidence and "
            "computes statistics. Use whenever the user asks for averages, "
            "trends, rankings, max/min values, or numeric comparisons."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": ["mean", "max", "min", "describe"],
                    "description": "The statistical operation to compute.",
                },
                "column": {
                    "type": "string",
                    "description": "Optional: restrict to a single numeric column.",
                },
                "data": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Optional explicit data; if omitted, tables are auto-extracted from context.",
                },
            },
            "required": ["operation"],
        }

    async def execute(self, **kwargs: Any) -> str:
        operation = str(kwargs.get("operation", "describe")).lower()
        column = kwargs.get("column")
        data = kwargs.get("data")
        context = kwargs.get("context", "")
        evidence: EvidencePackage | None = kwargs.get("evidence")

        # 1. Build DataFrame — prefer explicit data, then structured tables,
        #    then regex extraction from context.
        if isinstance(data, list) and data:
            try:
                df = pd.DataFrame(data)
            except Exception as e:
                return f"Error: could not build DataFrame from 'data': {e}"
        elif evidence is not None and evidence.tables:
            tables_md = "\n\n".join(t.markdown_content for t in evidence.tables)
            df = self._extract_markdown_table(tables_md)
            if df.empty:
                return "Error: no parseable table found in the evidence."
        else:
            df = self._extract_markdown_table(context)
            if df.empty:
                return "Error: no parseable table found in the provided context."

        if len(df) > self.MAX_ROWS:
            return f"Error: table exceeds max rows ({self.MAX_ROWS})."

        # 2. Restrict to numeric columns
        numeric = df.select_dtypes(include="number")
        if column and column in df.columns:
            numeric = df[[column]].select_dtypes(include="number")
        if numeric.empty:
            return (
                "Error: no numeric columns found. "
                f"Detected columns: {list(df.columns)}"
            )

        # 3. Compute
        if operation == "describe":
            result = numeric.describe().to_string()
        elif operation in ("mean", "max", "min"):
            result = getattr(numeric, operation)().to_string()
        else:
            return f"Error: unsupported operation '{operation}'."

        return (
            f"Data Analysis ({operation}) over columns "
            f"{list(numeric.columns)}:\n{result}"
        )

    def _extract_markdown_table(self, text: str) -> pd.DataFrame:
        """Find the largest markdown table in text and parse to DataFrame."""
        tables = re.findall(
            r"(^\|.*\|\s*(?:\n\|.*\|\s*)+)", text, re.MULTILINE
        )
        if not tables:
            return pd.DataFrame()

        best = max(tables, key=len)
        lines = [ln.strip() for ln in best.strip().split("\n") if ln.strip()]
        if len(lines) < 2:
            return pd.DataFrame()

        headers = [h.strip() for h in lines[0].strip("|").split("|")]
        rows: list[list[str]] = []
        for line in lines[1:]:
            cells = [c.strip() for c in line.strip("|").split("|")]
            # Skip separator row (|---|---|)
            if all(set(c) <= set("-: ") for c in cells):
                continue
            if len(cells) == len(headers):
                rows.append(cells)

        df = pd.DataFrame(rows, columns=headers)
        for col in df.columns:
            converted = pd.to_numeric(df[col], errors="coerce")
            if converted.notna().any():
                df[col] = converted
        return df
