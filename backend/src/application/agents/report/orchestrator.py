import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

import structlog

from src.application.agents.report.content_agent import ContentAgent
from src.application.agents.report.design_agent import DesignAgent
from src.domain.ports.llm import LLMClient
from src.domain.ports.report_renderer import ReportRenderer
from src.domain.value_objects.content_block import (
    CalloutBlock,
    ContentBlock,
    TextBlock,
    validate_block,
)
from src.domain.value_objects.design_spec import DesignSpec
from src.domain.value_objects.report_document import (
    CitedSource,
    ReportDocument,
    ReportSection,
)
from src.domain.value_objects.token_budget import TokenBudget
from src.infrastructure.reports.markdown_blocks import markdown_to_blocks

logger = structlog.get_logger(__name__)

_PLAN_PROMPT = """Given this user request, produce a report outline.

Request:
{request}

Return a JSON array of sections:
[
  {{"title": "...", "question": "...", "level": 1, "needs_rag": true}}
]

Rules:
- 3 to 8 content sections plus an optional conclusion.
- level 1 = main heading, level 2 = subsection under the previous level-1.
- needs_rag = true if the section requires document evidence to answer.
- needs_rag = false for narrative sections (Introduction, Conclusion) that
  summarize other sections.
- Return ONLY the JSON array. No prose.
"""


class ReportOrchestrator:
    """Coordinates plan → research (parallel) → design → render."""

    MAX_SECTIONS = 12

    def __init__(
        self,
        llm: LLMClient,
        content_agent: ContentAgent,
        design_agent: DesignAgent,
        renderer: ReportRenderer,
    ) -> None:
        self.llm = llm
        self.content_agent = content_agent
        self.design_agent = design_agent
        self.renderer = renderer

    async def generate(
        self,
        request: str,
        title: str | None = None,
        template_hint: str | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Yield progress events; final event contains the PDF bytes and spec."""
        # 1. PLAN
        yield {"event": "stage", "stage": "planning"}
        outline = await self._plan(request)

        yield {
            "event": "plan_ready",
            "sections": [
                {"title": s["title"], "level": s["level"]} for s in outline
            ],
        }

        # 2. RESEARCH (parallel)
        yield {"event": "stage", "stage": "researching"}
        sections, all_sources = await self._research_all(outline)

        # 3. DESIGN
        yield {"event": "stage", "stage": "designing"}
        document = ReportDocument(
            title=title or request[:80],
            sections=sections,
            sources=[CitedSource(**s) for s in all_sources[:30]],
        )
        spec = await self.design_agent.design(document, template_hint)

        yield {
            "event": "design_ready",
            "template": spec.template,
            "colors": spec.colors,
        }

        # 4. RENDER
        yield {"event": "stage", "stage": "rendering"}
        pdf_bytes, page_count = await self.renderer.render(document, spec)

        yield {
            "event": "pdf_ready",
            "pdf_bytes": pdf_bytes,
            "page_count": page_count,
            "spec": spec.model_dump(),
            "document": document.model_dump(mode="json"),
        }

    # ------------------------------------------------------------------ #
    # Plan                                                               #
    # ------------------------------------------------------------------ #

    async def _plan(self, request: str) -> list[dict]:
        prompt = _PLAN_PROMPT.format(request=request)
        try:
            response = await self.llm.generate(
                prompt,
                "You are a report planning assistant.",
                TokenBudget(max_tokens=1200),
                json_mode=True,
            )
            data = json.loads(response.content or "[]")
            if not isinstance(data, list) or not data:
                raise ValueError("Empty outline")
            outline = [
                {
                    "title": str(s.get("title", "Section")),
                    "question": str(s.get("question", s.get("title", ""))),
                    "level": int(s.get("level", 1)),
                    "needs_rag": bool(s.get("needs_rag", True)),
                }
                for s in data[: self.MAX_SECTIONS]
            ]
            return outline
        except Exception as e:
            logger.error(f"Planner failed; using fallback outline: {e}")
            return [
                {"title": "Overview", "question": request,
                 "level": 1, "needs_rag": True},
                {"title": "Analysis", "question": f"Details on: {request}",
                 "level": 1, "needs_rag": True},
            ]

    # ------------------------------------------------------------------ #
    # Research (parallel)                                                #
    # ------------------------------------------------------------------ #

    async def _research_all(
        self, outline: list[dict]
    ) -> tuple[list[ReportSection], list[dict]]:
        async def _one(idx: int, item: dict) -> tuple[ReportSection, list[dict]]:
            if not item["needs_rag"]:
                # Narrative section — the "question" text IS the body.
                # ContentBlock is an Annotated union; use the concrete class.
                return (
                    ReportSection(
                        title=item["title"],
                        level=item["level"],
                        blocks=[TextBlock(markdown=item["question"])],
                    ),
                    [],
                )
            try:
                _markdown, blocks, sources = await self.content_agent.research_section(
                    item["question"]
                )
                return (
                    ReportSection(
                        title=item["title"],
                        level=item["level"],
                        blocks=blocks,
                    ),
                    sources,
                )
            except Exception as e:
                logger.error(f"Section '{item['title']}' failed: {e}")
                return (
                    ReportSection(
                        title=item["title"],
                        level=item["level"],
                        blocks=[
                            CalloutBlock(
                                style="warning",
                                title="Section unavailable",
                                body="This section could not be generated.",
                            )
                        ],
                    ),
                    [],
                )

        results = await asyncio.gather(
            *[_one(i, item) for i, item in enumerate(outline)]
        )
        sections = [r[0] for r in results]
        all_sources: list[dict] = []
        seen: set[tuple[str, int]] = set()
        for _, sources in results:
            for s in sources:
                key = (s["doc_id"], s["page"])
                if key not in seen:
                    seen.add(key)
                    all_sources.append(s)
        return sections, all_sources
