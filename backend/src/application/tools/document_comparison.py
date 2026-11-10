from typing import Any

from src.domain.ports.tool import Tool


class DocumentComparison(Tool):
    @property
    def name(self) -> str:
        return "document_comparison"

    @property
    def description(self) -> str:
        return "Structures evidence to compare multiple documents based on a specific aspect."

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "aspect": {
                    "type": "string",
                    "description": "The aspect to compare (e.g., 'accuracy', 'methodology')",
                }
            },
            "required": ["aspect"],
        }

    async def execute(self, **kwargs: Any) -> str:
        aspect = kwargs.get("aspect", "")
        context = kwargs.get("context", "")
        # Returning the context along with the instruction forces the LLM to look at the data
        return f"Here is the context to compare based on '{aspect}':\n\n{context}"
