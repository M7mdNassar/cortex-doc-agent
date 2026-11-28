from datetime import UTC, datetime

import pytest

from src.domain.value_objects.content_block import (
    CalloutBlock,
    HeadingBlock,
    ListBlock,
    PageBreakBlock,
    QuoteBlock,
    TableBlock,
    TextBlock,
)
from src.domain.value_objects.design_spec import default_spec
from src.domain.value_objects.report_document import (
    ReportDocument,
    ReportSection,
)
from src.infrastructure.reports.weasyprint_renderer import WeasyPrintRenderer


def _doc() -> ReportDocument:
    return ReportDocument(
        title="Test Report",
        subtitle="Generated for verification",
        date=datetime(2026, 1, 15, tzinfo=UTC),
        sections=[
            ReportSection(
                title="Overview",
                level=1,
                blocks=[
                    HeadingBlock(level=2, text="Key Findings"),
                    TextBlock(markdown="Model X achieved **95%** accuracy."),
                    ListBlock(items=["Fast", "Accurate", "Robust"]),
                    TableBlock(
                        headers=["Model", "Accuracy"],
                        rows=[["X", "95%"], ["Y", "87%"]],
                    ),
                    CalloutBlock(
                        style="info",
                        title="Note",
                        body="All values are averages.",
                    ),
                    QuoteBlock(text="A quote.", attribution="Anonymous"),
                    PageBreakBlock(),
                    TextBlock(markdown="After break."),
                ],
            )
        ],
    )


@pytest.mark.asyncio
async def test_render_produces_valid_pdf():
    renderer = WeasyPrintRenderer()
    pdf, pages = await renderer.render(_doc(), default_spec("business"))

    assert pdf.startswith(b"%PDF-")
    assert pages >= 1
    assert len(pdf) > 5000


@pytest.mark.asyncio
async def test_render_is_deterministic():
    renderer = WeasyPrintRenderer()
    spec = default_spec("business")
    doc = _doc()

    pdf1, _ = await renderer.render(doc, spec)
    pdf2, _ = await renderer.render(doc, spec)
    assert pdf1 == pdf2
