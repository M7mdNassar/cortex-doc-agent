import re
from typing import Any

import pandas as pd
import structlog

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.tool import Tool

logger = structlog.get_logger(__name__)


class DataAnalysis(Tool):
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
            "trends, rankings, max/min values, standard deviation, variance, "
            "or numeric comparisons."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": ["mean", "max", "min", "std", "var", "describe"],
                    "description": (
                        "The statistical operation to compute. "
                        "Use 'describe' for a full summary (count, mean, std, min, quartiles, max)."
                    ),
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

        df, error = self._prepare_dataframe(data, evidence, context)
        if error:
            return error

        numeric = self._filter_numeric(df, column)
        if numeric.empty:
            return f"Error: no numeric columns found. Detected columns: {list(df.columns)}"

        return self._compute_stats(numeric, operation)

    def _prepare_dataframe(
        self, data: Any, evidence: EvidencePackage | None, context: str
    ) -> tuple[pd.DataFrame, str | None]:
        # 1. Explicit data takes priority
        if isinstance(data, list) and data:
            try:
                return pd.DataFrame(data), None
            except Exception as e:
                return pd.DataFrame(), f"Error: could not build DataFrame from 'data': {e}"

        # 2. Structured tables from evidence
        if evidence is not None and evidence.tables:
            tables_md = "\n\n".join(t.markdown_content for t in evidence.tables)
            df = self._extract_markdown_table(tables_md)
            if df.empty:
                return pd.DataFrame(), "Error: no parseable table found in the evidence."
            return df, None

        # 3. Fallback: parse the raw context string
        df = self._extract_markdown_table(context)
        if df.empty:
            return pd.DataFrame(), "Error: no parseable table found in the provided context."

        if len(df) > self.MAX_ROWS:
            return pd.DataFrame(), f"Error: table exceeds max rows ({self.MAX_ROWS})."

        return df, None

    def _filter_numeric(self, df: pd.DataFrame, column: str | None) -> pd.DataFrame:
        numeric = df.select_dtypes(include="number")
        if column and column in df.columns:
            numeric = df[[column]].select_dtypes(include="number")
        return numeric

    def _compute_stats(self, numeric: pd.DataFrame, operation: str) -> str:
        if operation == "describe":
            result = numeric.describe().to_string()
        elif operation in ("mean", "max", "min", "std", "var"):
            result = getattr(numeric, operation)().to_string()
        else:
            return f"Error: unsupported operation '{operation}'."

        return f"Data Analysis ({operation}) over columns {list(numeric.columns)}:\n{result}"

    def _extract_markdown_table(self, text: str) -> pd.DataFrame:
        """Find the largest markdown table in text and parse to DataFrame."""
        tables = re.findall(r"(^\|.*\|\s*(?:\n\|.*\|\s*)+)", text, re.MULTILINE)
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
            # Skip the separator row (e.g., |---|---|)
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
