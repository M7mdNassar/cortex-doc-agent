from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domain.value_objects.content_block import TextBlock
from src.application.agents.report.orchestrator import ReportOrchestrator
from src.domain.value_objects.design_spec import default_spec


def _block(kind: str, **kwargs):
    """Test helper: build a ContentBlock by kind string."""
    if kind == "text":
        return TextBlock(**kwargs)
    raise ValueError(f"Unknown block kind: {kind!r}")


@pytest.mark.asyncio
async def test_orchestrator_yields_expected_stages():
    llm = AsyncMock()
    llm.generate.return_value = MagicMock(
        content='[{"title":"Overview","question":"What?","level":1,"needs_rag":true}]',
        tool_calls=[],
    )

    content_agent = MagicMock()
    content_agent.research_section = AsyncMock(
        return_value=("body", [_block("text", markdown="body")], [])
    )

    design_agent = MagicMock()
    design_agent.design = AsyncMock(return_value=default_spec("business"))

    renderer = MagicMock()
    renderer.render = AsyncMock(return_value=(b"%PDF-1.4 test", 3))

    orch = ReportOrchestrator(llm, content_agent, design_agent, renderer)

    events = [e async for e in orch.generate("test request")]

    assert events[0]["event"] == "stage"
    assert any(e["event"] == "plan_ready" for e in events)
    assert any(e["event"] == "design_ready" for e in events)
    final = next(e for e in events if e["event"] == "pdf_ready")
    assert final["page_count"] == 3
    assert final["pdf_bytes"].startswith(b"%PDF-")
