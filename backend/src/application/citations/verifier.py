import re

import structlog

from src.domain.entities.chunk import Chunk
from src.domain.entities.evidence import EvidencePackage

logger = structlog.get_logger(__name__)

_FILE_EXT = re.compile(r"\.(pdf|docx|txt|md)$", re.IGNORECASE)
_DIGITS = re.compile(r"\d+")


class CitationVerifier:
    """Strips hallucinated [doc_name, p. N] citations from LLM output.

    Match order:
      1. Exact normalized-name match (lowercase + stripped extension)
      2. Exact document_id match

    Substring fallback is intentionally REMOVED — "report.pdf" matching
    "annual_report.pdf" was silently mis-attributing claims.
    """

    def __init__(self) -> None:
        # Matches: [doc.pdf, p. 3], [doc.pdf, p. 3-4], [doc.pdf, pp. 3, 4],
        # [doc.pdf, page 3]
        self.pattern = re.compile(
            r"[\[【]\s*([^,]+?)\s*,\s*(?:p\.|pp\.|page|pages)\s*"
            r"(\d+(?:[\s,-]+\d+)*)\s*[\]】]",
            re.IGNORECASE,
        )

    @staticmethod
    def _normalize(name: str) -> str:
        return _FILE_EXT.sub("", name.strip().lower()).strip()

    def _find_chunk(
        self, doc_identifier: str, page: int, evidence: EvidencePackage
    ) -> Chunk | None:
        doc_base = self._normalize(doc_identifier)
        if not doc_base:
            return None

        # 1. Exact normalized-name match
        for chunk in evidence.chunks:
            c_name = chunk.metadata.get("doc_name", "")
            if c_name and self._normalize(c_name) == doc_base and chunk.page == page:
                return chunk

        # 2. Exact document_id match
        for chunk in evidence.chunks:
            if str(chunk.document_id) == doc_identifier and chunk.page == page:
                return chunk

        return None

    def verify_and_fix(self, answer: str, evidence: EvidencePackage) -> str:
        def replace_match(match: re.Match[str]) -> str:
            doc_identifier = match.group(1).strip()
            page_str = match.group(2)

            digits = _DIGITS.findall(page_str)
            if not digits:
                return ""

            page = int(digits[0])

            chunk = self._find_chunk(doc_identifier, page, evidence)
            if chunk is not None:
                c_name = chunk.metadata.get("doc_name") or doc_identifier
                return f"[{c_name}, p. {page}]"

            logger.warning(f"Hallucinated citation stripped: {match.group(0)}")
            return ""

        return self.pattern.sub(replace_match, answer)

    # ------------------------------------------------------------------ #
    # M7 helpers — used by the Orchestrator to derive citations from the
    # *verified* answer rather than from the raw evidence set.
    # ------------------------------------------------------------------ #

    def extract_cited_pairs(self, answer: str) -> set[tuple[str, int]]:
        """Return (normalized_doc_identifier, page) for every citation in ``answer``.

        Uses the same normalization as ``verify_and_fix`` so a citation that
        survived verification will always match here.
        """
        pairs: set[tuple[str, int]] = set()
        for m in self.pattern.finditer(answer):
            doc_ident = self._normalize(m.group(1).strip())
            digits = _DIGITS.findall(m.group(2))
            if digits and doc_ident:
                pairs.add((doc_ident, int(digits[0])))
        return pairs

    def chunk_was_cited(self, chunk: Chunk, cited_pairs: set[tuple[str, int]]) -> bool:
        """True if ``chunk``'s (doc, page) matches one of the cited pairs.

        Mirrors ``_find_chunk``'s matching rules so a citation that survived
        ``verify_and_fix`` will always map to exactly one chunk here.
        """
        for doc_ident, page in cited_pairs:
            if chunk.page != page:
                continue
            c_name = chunk.metadata.get("doc_name", "")
            if c_name and self._normalize(c_name) == doc_ident:
                return True
            if str(chunk.document_id) == doc_ident:
                return True
        return False
