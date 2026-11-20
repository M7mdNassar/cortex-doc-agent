import asyncio
from pathlib import Path

import structlog
from jinja2 import Environment, FileSystemLoader, select_autoescape

from src.domain.ports.report_renderer import ReportRenderer
from src.domain.value_objects.content_block import (
    CalloutBlock,
    ChartBlock,
    CodeBlock,
    HeadingBlock,
    ImageBlock,
    ListBlock,
    PageBreakBlock,
    QuoteBlock,
    TableBlock,
    TextBlock,
)
from src.domain.value_objects.design_spec import DesignSpec
from src.domain.value_objects.report_document import ReportDocument

from .chart_renderer import ChartRenderer
from .css_sanitizer import sanitize_custom_css

logger = structlog.get_logger(__name__)

_BLOCK_TEMPLATES: list[tuple[type, str]] = [
    (HeadingBlock, "partials/heading.html.jinja"),
    (TextBlock, "partials/text.html.jinja"),
    (ListBlock, "partials/list.html.jinja"),
    (TableBlock, "partials/table.html.jinja"),
    (ImageBlock, "partials/image.html.jinja"),
    (CalloutBlock, "partials/callout.html.jinja"),
    (QuoteBlock, "partials/quote.html.jinja"),
    (CodeBlock, "partials/code.html.jinja"),
]

class WeasyPrintRenderer(ReportRenderer):
    """Jinja2 + WeasyPrint. Deterministic — same inputs, same PDF."""

    def __init__(self, templates_dir: Path | None = None) -> None:
        base = templates_dir or Path(__file__).parent / "templates"
        self.env = Environment(
            loader=FileSystemLoader(str(base)),
            autoescape=select_autoescape(["html", "jinja"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        # Register the block renderers as Jinja macros.
        self.env.filters["render_block"] = self._render_block
        # markdown-it → HTML with HTML disabled (safe).
        from markdown_it import MarkdownIt

        self._md = MarkdownIt("commonmark", {"html": False}).enable("table")
        self.env.filters["render_markdown"] = lambda s: self._md.render(s or "")
        self.env.filters["format_date"] = lambda d: d.strftime("%B %d, %Y")

    async def render(self, document: ReportDocument, spec: DesignSpec) -> tuple[bytes, int]:
        return await asyncio.to_thread(self._render_sync, document, spec)

    # ------------------------------------------------------------------ #
    # Sync internals                                                     #
    # ------------------------------------------------------------------ #

    def _render_sync(self, document: ReportDocument, spec: DesignSpec) -> tuple[bytes, int]:
        css = self._build_css(spec)
        chart_renderer = ChartRenderer(spec.colors, spec.fonts["body"].family)

        # Pre-render chart blocks (async in sync context — use run_coroutine)
        for section in document.sections:
            for block in section.blocks:
                if isinstance(block, ChartBlock):
                    # WeasyPrint accepts data URIs directly in <img src="">
                    block_uri = asyncio.run(chart_renderer.render(block))
                    # Stash on the block via a sidecar dict — Pydantic frozen?
                    # Blocks aren't frozen, so we can use a private attr.
                    object.__setattr__(block, "_rendered_uri", block_uri)

        template_name = f"{spec.template}.html.jinja"
        try:
            template = self.env.get_template(template_name)
        except Exception:
            # Fallback if the specific template doesn't exist yet.
            template = self.env.get_template("base.html.jinja")

        html = template.render(
            document=document,
            spec=spec,
            css=css,
            custom_css=sanitize_custom_css(spec.custom_css),
        )

        from weasyprint import HTML

        pdf_bytes = HTML(string=html).write_pdf()
        page_count = pdf_bytes.count(b"/Type /Page") - pdf_bytes.count(b"/Type /Pages")
        # Fallback: WeasyPrint metadata
        try:
            from weasyprint import HTML as _HTML

            doc = _HTML(string=html).render()
            page_count = len(doc.pages)
        except Exception:
            pass

        return pdf_bytes, max(page_count, 1)

    def _build_css(self, spec: DesignSpec) -> str:
        tpl = self.env.get_template("styles.css.jinja")
        return tpl.render(spec=spec)

    def _render_block(self, block) -> str:
        """Dispatch a ContentBlock to the appropriate partial template."""
        if isinstance(block, ChartBlock):
            return self.env.get_template("partials/chart.html.jinja").render(
                b=block, rendered_uri=getattr(block, "_rendered_uri", "")
            )
        if isinstance(block, PageBreakBlock):
            return self.env.get_template("partials/pagebreak.html.jinja").render()

        for block_cls, template_name in _BLOCK_TEMPLATES:
            if isinstance(block, block_cls):
                return self.env.get_template(template_name).render(b=block)
        return ""
