import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.agents.analyst.analyst_agent import AnalysisResult
from src.application.agents.orchestrator.orchestrator import Orchestrator
from src.domain.entities.evidence import EvidencePackage
from src.domain.value_objects.rewritten_query import RewrittenQuery


def _parse(event_chunk: str) -> tuple[str, dict]:
    """Parse a single SSE frame produced by Orchestrator._sse()."""
    lines = event_chunk.strip().split("\n")
    assert lines[0].startswith("event: "), lines[0]
    assert lines[1].startswith("data: "), lines[1]
    return lines[0][len("event: ") :], json.loads(lines[1][len("data: ") :])


async def _collect(gen) -> list[tuple[str, dict]]:
    return [_parse(c) async for c in gen]


def _make_answer_agent(tokens: list[str]) -> MagicMock:
    async def stream_impl(_question, _evidence, _analysis_context):
        for tok in tokens:
            yield tok

    agent = MagicMock()
    agent.stream = stream_impl
    return agent


@pytest.mark.asyncio
async def test_orchestrator_happy_path(sample_chunks):
    mock_rewriter = AsyncMock()
    mock_rewriter.rewrite.return_value = RewrittenQuery(
        query="average accuracy",
        resolved_question="What is the average accuracy?",
        filters={},
    )

    mock_retriever = AsyncMock()
    mock_retriever.retrieve.return_value = EvidencePackage(chunks=sample_chunks)

    mock_analyst = AsyncMock()
    mock_analyst.analyze.return_value = AnalysisResult(
        has_enough_evidence=True,
        missing_info="",
        accumulated_context="Calculated average: 87.5",
    )

    # M7: cite BOTH chunks so the post-verification citation filter yields
    # two entries. Before M7, every evidence chunk appeared as a citation
    # regardless of whether it was actually referenced.
    mock_answer = _make_answer_agent(
        [
            "The answer is ",
            "87.5% ",
            "[doc_123456789, p. 1] and [doc_123456789, p. 2].",
        ]
    )

    mock_verifier = MagicMock()
    mock_verifier.verify_and_fix.side_effect = lambda x, _evidence: x
    # Provide real extract/match so M7's citation filter can run in the test.
    from src.application.citations.verifier import CitationVerifier

    real_verifier = CitationVerifier()
    mock_verifier.extract_cited_pairs = real_verifier.extract_cited_pairs
    mock_verifier.chunk_was_cited = real_verifier.chunk_was_cited

    orchestrator = Orchestrator(
        mock_rewriter, mock_retriever, mock_analyst, mock_answer, mock_verifier
    )

    events = await _collect(orchestrator.process_stream("What is the average accuracy?"))

    states = [d["state"] for e, d in events if e == "state"]
    assert states == ["retrieving", "analyzing", "answering"]

    full_answer = "".join(d["token"] for e, d in events if e == "token")
    assert "[doc_123456789, p. 1]" in full_answer

    metadata = next(d for e, d in events if e == "metadata")
    assert metadata["conversation_id"]
    assert len(metadata["citations"]) == 2
    assert metadata["evidence_count"] == 2

    # Single-pass — no feedback loop.
    assert mock_retriever.retrieve.call_count == 1
    assert mock_analyst.analyze.call_count == 1
    assert not any(e == "feedback" for e, _ in events)


@pytest.mark.asyncio
async def test_orchestrator_feedback_loop(sample_chunks):
    mock_rewriter = AsyncMock()
    mock_rewriter.rewrite.return_value = RewrittenQuery(
        query="accuracy", resolved_question="What is the accuracy?", filters={}
    )

    mock_retriever = AsyncMock()
    mock_retriever.retrieve.return_value = EvidencePackage(chunks=sample_chunks)

    mock_analyst = AsyncMock()
    mock_analyst.analyze.side_effect = [
        AnalysisResult(
            has_enough_evidence=False,
            missing_info="Need financials",
            accumulated_context="",
        ),
        AnalysisResult(
            has_enough_evidence=True,
            missing_info="",
            accumulated_context="",
        ),
    ]

    mock_answer = _make_answer_agent(["Final answer."])
    mock_verifier = MagicMock()
    mock_verifier.verify_and_fix.side_effect = lambda x, _evidence: x
    # M7: no citations in the answer → citations list is empty (real
    # extract_cited_pairs returns the empty set).
    from src.application.citations.verifier import CitationVerifier

    real_verifier = CitationVerifier()
    mock_verifier.extract_cited_pairs = real_verifier.extract_cited_pairs
    mock_verifier.chunk_was_cited = real_verifier.chunk_was_cited

    orchestrator = Orchestrator(
        mock_rewriter, mock_retriever, mock_analyst, mock_answer, mock_verifier
    )

    events = await _collect(orchestrator.process_stream("What is the accuracy?"))

    assert mock_retriever.retrieve.call_count == 2
    assert mock_analyst.analyze.call_count == 2

    feedback = [d for e, d in events if e == "feedback"]
    assert any("Need financials" in f["message"] for f in feedback)


@pytest.mark.asyncio
async def test_orchestrator_feedback_loop_runs_even_after_tool_use(sample_chunks):
    """Regression for the old used_tools short-circuit.

    The Analyst runs the Calculator, still declares insufficient evidence,
    and provides a missing_info. The loop MUST fire again regardless of
    which tools were used.
    """
    mock_rewriter = AsyncMock()
    mock_rewriter.rewrite.return_value = RewrittenQuery(
        query="accuracy",
        resolved_question="Compare accuracy across papers",
        filters={},
    )

    mock_retriever = AsyncMock()
    mock_retriever.retrieve.return_value = EvidencePackage(chunks=sample_chunks)

    mock_analyst = AsyncMock()
    mock_analyst.analyze.side_effect = [
        AnalysisResult(
            has_enough_evidence=False,
            missing_info="Need the F1 score from paper2",
            accumulated_context="[Tool Result - calculator]: 87.5",
            used_tools=["calculator"],
        ),
        AnalysisResult(
            has_enough_evidence=True,
            missing_info="",
            accumulated_context="[Tool Result - calculator]: 87.5",
            used_tools=["calculator"],
        ),
    ]

    mock_answer = _make_answer_agent(["ok"])
    mock_verifier = MagicMock()
    mock_verifier.verify_and_fix.side_effect = lambda x, _evidence: x
    from src.application.citations.verifier import CitationVerifier

    real_verifier = CitationVerifier()
    mock_verifier.extract_cited_pairs = real_verifier.extract_cited_pairs
    mock_verifier.chunk_was_cited = real_verifier.chunk_was_cited

    orchestrator = Orchestrator(
        mock_rewriter, mock_retriever, mock_analyst, mock_answer, mock_verifier
    )

    await _collect(orchestrator.process_stream("Compare accuracy across papers"))

    assert mock_retriever.retrieve.call_count == 2
    assert mock_analyst.analyze.call_count == 2
