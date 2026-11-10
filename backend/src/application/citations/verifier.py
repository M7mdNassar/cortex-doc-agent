import re

import structlog

from src.domain.entities.evidence import EvidencePackage

logger = structlog.get_logger(__name__)


class CitationVerifier:
    def __init__(self) -> None:
        # Matches [sample.pdf, p. 12], 【sample.pdf, p. 12】, etc.
        self.pattern = re.compile(r"[\[【]\s*([^,]+?)\s*,\s*p\.\s*(\d+)\s*[\]】]")

    def verify_and_fix(self, answer: str, evidence: EvidencePackage) -> str:
        def replace_match(match: re.Match[str]) -> str:
            doc_identifier = match.group(1).strip()
            page = int(match.group(2))

            # Find the exact chunk in the evidence
            for chunk in evidence.chunks:
                c_name = chunk.metadata.get("doc_name", "Unknown")
                c_id = str(chunk.document_id)

                # Robust matching (handles truncation and casing)
                if (
                    doc_identifier.lower() in c_name.lower()
                    or c_name.lower() in doc_identifier.lower()
                    or doc_identifier == c_id
                ) and chunk.page == page:
                    # Return the clean text, no markdown links!
                    return f"[{c_name}, p. {page}]"

            logger.warning(f"Hallucinated citation stripped: {match.group(0)}")
            return ""  # Strip invalid citation

        return self.pattern.sub(replace_match, answer)
