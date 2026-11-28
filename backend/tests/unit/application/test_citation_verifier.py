from src.application.citations.verifier import CitationVerifier
from src.domain.entities.evidence import EvidencePackage


def test_citation_verifier_strips_hallucinations(sample_chunks):
    """doc_id-based citation that matches evidence is kept; invalid page is stripped."""
    verifier = CitationVerifier()
    evidence = EvidencePackage(chunks=sample_chunks)

    raw_answer = (
        "Model X is great [doc_123456789, p. 1]. But Model Z is better [doc_123456789, p. 5]."
    )

    verified = verifier.verify_and_fix(raw_answer, evidence)

    # Valid citation kept (in original doc_id form since metadata has no doc_name)
    assert "[doc_123456789, p. 1]" in verified
    # Invalid page stripped
    assert "p. 5" not in verified


def test_citation_verifier_prefers_doc_name_when_available(sample_chunks):
    """When metadata carries doc_name, the canonical name replaces the raw text."""
    # Simulate production: chunks always have doc_name in metadata
    for c in sample_chunks:
        c.metadata["doc_name"] = "report.pdf"

    verifier = CitationVerifier()
    evidence = EvidencePackage(chunks=sample_chunks)

    raw_answer = "Model X is 95% [doc_123456789, p. 1]."

    verified = verifier.verify_and_fix(raw_answer, evidence)

    assert "[report.pdf, p. 1]" in verified


def test_citation_verifier_strips_unknown_documents(sample_chunks):
    """Citations for documents not in evidence are stripped entirely."""
    verifier = CitationVerifier()
    evidence = EvidencePackage(chunks=sample_chunks)

    raw_answer = "Fact [nonexistent.pdf, p. 1]."

    verified = verifier.verify_and_fix(raw_answer, evidence)

    assert "nonexistent.pdf" not in verified
    assert verified.strip() == "Fact ."
