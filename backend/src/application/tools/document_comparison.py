import re
from typing import Any

import structlog

from src.domain.entities.evidence import EvidencePackage
from src.domain.ports.tool import Tool

logger = structlog.get_logger(__name__)


class DocumentComparison(Tool):
    """Groups evidence by document for side-by-side comparison.

    Prefers the structured `evidence` kwarg (passed by AnalystAgent).
    Falls back to regex-parsing `context` only if evidence is missing.
    """

    PER_EXCERPT_CHARS = 400
    MAX_TOTAL_CHARS = 6000

    _ENTRY_PATTERN = re.compile(
        r"\[\d+\]\s*Document:\s*(.+?)\s+\|\s+Page:\s*(\d+)(?:\s*\[TABLE\])?:\s*(.*?)"
        r"(?=\n\[\d+\]\s*Document:|\Z)",
        re.DOTALL,
    )

    @property
    def name(self) -> str:
        return "document_comparison"

    @property
    def description(self) -> str:
        return (
            "Organizes evidence by document to enable side-by-side comparison. "
            "Returns a structured breakdown: each document with its relevant "
            "excerpts and page numbers. Use when the user asks to compare "
            "documents, methodologies, or models."
        )

    @property
    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "aspect": {
                    "type": "string",
                    "description": "The aspect to compare (e.g., 'accuracy', 'methodology').",
                }
            },
            "required": ["aspect"],
        }

    async def execute(self, **kwargs: Any) -> str:
        aspect = str(kwargs.get("aspect", "")).strip()
        evidence: EvidencePackage | None = kwargs.get("evidence")
        context = str(kwargs.get("context", "")).strip()

        if not aspect:
            return (
                "Error: 'aspect' is required. "
                "Specify what to compare (e.g., 'accuracy', 'methodology')."
            )

        grouped: dict[str, list[tuple[int, str]]] = {}

        # Preferred path: structured evidence.
        if evidence is not None and evidence.chunks:
            for chunk in evidence.chunks:
                name = chunk.metadata.get("doc_name", "unknown")
                grouped.setdefault(name, []).append((chunk.page, chunk.text))
        else:
            # Fallback: parse the flat context string.
            if not context:
                return "Error: no evidence provided to compare."
            for doc_name, page_str, text in self._ENTRY_PATTERN.findall(context):
                try:
                    page = int(page_str)
                except ValueError:
                    continue
                grouped.setdefault(doc_name.strip(), []).append((page, text.strip()))

        if not grouped:
            return "Error: no evidence found to compare."

        if len(grouped) == 1:
            only = next(iter(grouped))
            return (
                f"Only one document found in evidence: {only}. "
                f"A comparison requires at least two documents."
            )

        return self._format_multi_document(grouped, aspect)

    # ------------------------------------------------------------------ #
    # Helpers                                                            #
    # ------------------------------------------------------------------ #

    def _format_multi_document(
        self,
        grouped: dict[str, list[tuple[int, str]]],
        aspect: str,
    ) -> str:
        lines: list[str] = [
            f"=== Evidence grouped for comparison on aspect: '{aspect}' ===",
            f"Found {len(grouped)} documents: {', '.join(grouped.keys())}",
            "",
        ]
        total_chars = sum(len(ln) for ln in lines)

        for idx, (doc_name, excerpts) in enumerate(grouped.items(), start=1):
            header = f"## Document {idx}: {doc_name} ({len(excerpts)} excerpt(s))"
            lines.append(header)
            total_chars += len(header)

            truncated = False
            for page, text in excerpts:
                line = f"  - (p.{page}) {self._trim(text)}"
                lines.append(line)
                total_chars += len(line)
                if total_chars > self.MAX_TOTAL_CHARS:
                    lines.append("\n[... additional excerpts truncated ...]")
                    truncated = True
                    break
            lines.append("")
            if truncated:
                break

        lines.append(
            f"INSTRUCTION: Compare these documents strictly on '{aspect}'. "
            f"For each document, state what it says about this aspect. "
            f"Then produce a side-by-side comparison (a small Markdown table "
            f"or bullet points). Cite each claim as [doc_name, p. N]."
        )
        return "\n".join(lines)

    def _trim(self, text: str) -> str:
        collapsed = re.sub(r"\s+", " ", text).strip()
        if len(collapsed) <= self.PER_EXCERPT_CHARS:
            return collapsed
        return collapsed[: self.PER_EXCERPT_CHARS].rstrip() + "..."
