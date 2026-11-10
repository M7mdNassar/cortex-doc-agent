from typing import Any

import pandas as pd
import structlog

from src.domain.ports.tool import Tool

logger = structlog.get_logger(__name__)


class DataAnalysis(Tool):
    @property
    def name(self) -> str:
        return "data_analysis"

    @property
    def description(self) -> str:
        return "Analyzes tabular data to find trends, averages, and rankings. Requires a list of dictionaries."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "data": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "A list of records (dictionaries) to analyze",
                },
                "operation": {
                    "type": "string",
                    "enum": ["mean", "max", "min", "describe"],
                    "description": "The pandas operation to run",
                },
            },
            "required": ["data", "operation"],
        }

    async def execute(self, **kwargs: Any) -> str:
        data = kwargs.get("data", [])
        operation = kwargs.get("operation", "describe")

        if not data:
            return "Error: No data provided for analysis."

        try:
            df = pd.DataFrame(data)

            if operation == "mean":
                result = df.mean(numeric_only=True).to_dict()
            elif operation == "max":
                result = df.max(numeric_only=True).to_dict()
            elif operation == "min":
                result = df.min(numeric_only=True).to_dict()
            else:
                result = df.describe().to_dict()

            return f"Data Analysis ({operation}):\n{str(result)}"
        except Exception as e:
            return f"Data Analysis Error: {e}"
