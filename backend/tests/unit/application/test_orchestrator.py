from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.agents.analyst.analyst_agent import AnalysisResult
from src.application.agents.orchestrator.orchestrator import Orchestrator, State
from src.domain.entities.evidence import EvidencePackage
from src.domain.value_objects.rewritten_query import RewrittenQuery


@pytest.mark.asyncio
async def test_orchestrator_happy_path(sample_chunks):
    mock_rewriter = AsyncMock()
    mock_rewriter.rewrite.return_value = RewrittenQuery(query="rewritten query", filters={})

    mock_retriever = AsyncMock()
    mock_retriever.retrieve.return_value = EvidencePackage(chunks=sample_chunks)

    mock_analyst = AsyncMock()
    # Add accumulated_context to the mock
    mock_analyst.analyze.return_value = AnalysisResult(
        has_enough_evidence=True, missing_info="", accumulated_context="Calculated average: 87.5"
    )

    mock_answer = AsyncMock()
    mock_answer.generate.return_value = "The answer is 87.5% [doc_123456789, p. 1]."

    mock_verifier = MagicMock()
    mock_verifier.verify_and_fix.side_effect = lambda x, y: x

    orchestrator = Orchestrator(
        mock_rewriter, mock_retriever, mock_analyst, mock_answer, mock_verifier
    )

    result = await orchestrator.process("What is the average accuracy?")

    assert result["state"] == State.ANSWER_READY.value
    assert result["loops"] == 0
    assert "[doc_123456789, p. 1]" in result["answer"]

    # Verify the Answer Agent received the tool context
    mock_answer.generate.assert_called_once_with(
        "What is the average accuracy?",
        mock_retriever.retrieve.return_value,
        "Calculated average: 87.5",
    )


@pytest.mark.asyncio
async def test_orchestrator_feedback_loop(sample_chunks):
    mock_rewriter = AsyncMock()
    mock_rewriter.rewrite.return_value = RewrittenQuery(query="rewritten query", filters={})

    mock_retriever = AsyncMock()
    mock_retriever.retrieve.return_value = EvidencePackage(chunks=sample_chunks)

    # First time it says NO, second time it says YES
    mock_analyst = AsyncMock()
    mock_analyst.analyze.side_effect = [
        AnalysisResult(
            has_enough_evidence=False, missing_info="Need financials", accumulated_context=""
        ),
        AnalysisResult(has_enough_evidence=True, missing_info="", accumulated_context=""),
    ]

    mock_answer = AsyncMock()
    mock_answer.generate.return_value = "Final answer."
    mock_verifier = MagicMock()
    mock_verifier.verify_and_fix.return_value = "Final answer."

    orchestrator = Orchestrator(
        mock_rewriter, mock_retriever, mock_analyst, mock_answer, mock_verifier
    )

    result = await orchestrator.process("What is the accuracy?")

    assert result["loops"] == 1
    assert mock_analyst.analyze.call_count == 2
    assert mock_retriever.retrieve.call_count == 2
