import json

import structlog

from src.domain.ports.llm import LLMClient
from src.domain.value_objects.design_spec import DesignSpec, default_spec
from src.domain.value_objects.report_document import ReportDocument
from src.domain.value_objects.token_budget import TokenBudget

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = """You are a professional PDF report designer.

Output ONE DesignSpec JSON object matching the schema. No prose, no
markdown, no code fences.

Available templates: academic, business, technical, executive, legal
Available fonts:
  - Sans: Inter, Open Sans, Lato, Noto Sans
  - Serif: Noto Serif
  - Mono: JetBrains Mono, Fira Code

Rules:
- Choose a template that matches the report tone.
- Ensure text vs background contrast is >= 4.5:1 (WCAG AA).
- Heading colors need >= 3:1 contrast.
- Use no more than 3 accent colors.
- A4 portrait with 20-25mm margins is the safe default.
- Every font must come from the allowed list above.
- Font sizes: body 10-12pt, h1 20-26pt, h2 14-18pt, h3 12-14pt, h4 11-13pt.
- Return ONLY the JSON object.

DesignSpec schema (all required unless stated):
{
  "template": "business",
  "page_size": "A4",
  "orientation": "portrait",
  "margins_mm": {"top": 22, "right": 20, "bottom": 22, "left": 20},
  "fonts": {
    "body": {"family": "Inter", "size_pt": 11, "weight": "normal", "color": "#1a1a1a", "line_height": 1.5},
    "h1": {"family": "Inter", "size_pt": 22, "weight": "bold", "color": "#1e40af", "line_height": 1.2},
    "h2": {"family": "Inter", "size_pt": 16, "weight": "bold", "color": "#1e40af", "line_height": 1.3},
    "h3": {"family": "Inter", "size_pt": 13, "weight": "bold", "color": "#1a1a1a", "line_height": 1.4},
    "h4": {"family": "Inter", "size_pt": 11.5, "weight": "bold", "color": "#1a1a1a", "line_height": 1.4},
    "caption": {"family": "Inter", "size_pt": 9, "weight": "normal", "color": "#64748b", "line_height": 1.4},
    "code": {"family": "JetBrains Mono", "size_pt": 9.5, "weight": "normal", "color": "#1a1a1a", "line_height": 1.4},
    "footer": {"family": "Inter", "size_pt": 8.5, "weight": "normal", "color": "#64748b", "line_height": 1.2}
  },
  "colors": {
    "primary": "#1e40af", "secondary": "#475569", "accent": "#0ea5e9",
    "text": "#1a1a1a", "background": "#ffffff", "muted": "#64748b", "border": "#e2e8f0"
  },
  "spacing": {"paragraph": 8, "section": 16, "heading_above": 12, "heading_below": 8},
  "cover_page": {"enabled": true, "layout": "centered"},
  "header": {"enabled": true, "text_center": null, "show_page_numbers": false},
  "footer": {"enabled": true, "show_page_numbers": true},
  "table_of_contents": true,
  "custom_css": null
}"""


class DesignAgent:
    """Single LLM call → validated DesignSpec with one retry on validation failure."""

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    async def design(
        self, document: ReportDocument, template_hint: str | None = None
    ) -> DesignSpec:
        outline = "\n".join(
            f"- [{s.level}] {s.title} ({len(s.blocks)} blocks)" for s in document.sections
        )
        prompt = (
            f"Report title: {document.title}\n"
            f"Sections:\n{outline}\n"
            f"Template hint: {template_hint or 'auto-select'}"
        )

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                response = await self.llm.generate(
                    prompt,
                    _SYSTEM_PROMPT,
                    TokenBudget(max_tokens=1500),
                    json_mode=True,
                )
                data = self._parse_json(response.content or "")
                return DesignSpec.model_validate(data)
            except Exception as e:
                last_error = e
                logger.warning(f"DesignAgent attempt {attempt + 1} failed: {e}")

        template = template_hint or "business"
        logger.error(
            f"DesignAgent failed twice — falling back to default '{template}' spec: {last_error}"
        )
        return default_spec(template)

    @staticmethod
    def _parse_json(content: str) -> dict:
        # Strip code fences if the model added them despite json_mode.
        content = content.strip()
        if content.startswith("```"):
            lines = content.splitlines()
            content = "\n".join(lines[1:-1]) if len(lines) > 2 else content
        return json.loads(content)
