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
        expression = str(kwargs.get("expression", "")).strip()

        if not expression:
            return "Math Error: No expression provided."

        # DoS guard — reject absurdly long expressions
        if len(expression) > 500:
            return "Math Error: Expression too long (max 500 characters)."

        try:
            raw = numexpr.evaluate(expression)

            # Scalar → item() works.
            # Array of size > 1 → item() raises ValueError; report clearly.
            if hasattr(raw, "item"):
                try:
                    result = raw.item()
                except (ValueError, AttributeError):
                    return (
                        "Math Error: Expression produced multiple values. "
                        "Provide a scalar expression (e.g. '(92+95)/2')."
                    )
            else:
                result = raw

            return f"The final result of the calculation {expression} is {result}"

        except Exception as e:
            return f"Math Error: {e}"
