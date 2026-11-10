from typing import Any

import numexpr

from src.domain.ports.tool import Tool


class Calculator(Tool):
    @property
    def name(self) -> str:
        return "calculator"

    @property
    def description(self) -> str:
        return "Calculates mathematical expressions. Use for percentages, averages, and arithmetic."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "The math expression (e.g. '(3.21 / 4.0) * 100')",
                }
            },
            "required": ["expression"],
        }

    async def execute(self, **kwargs: Any) -> str:
        expression = kwargs.get("expression", "")
        if not expression:
            return "Math Error: No expression provided."
        try:
            result = numexpr.evaluate(expression).item()
            return f"The final result of the calculation {expression} is {result}"
        except Exception as e:
            return f"Math Error: {e}"
