import hashlib
import re
from typing import Any

from src.domain.entities.chunk import Chunk
from src.domain.value_objects.chunk_id import ChunkId
from src.domain.value_objects.document_id import DocumentId
from src.domain.value_objects.parsed_element import ParsedElement

# Sentence boundary: punctuation followed by whitespace + capital/digit/quote.
_SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9"\'(\[])')

# A numbered list marker is the *entire* current sentence, e.g. "1." / "12."
# — matched against the current piece, not the accumulated prefix.
_LIST_MARKER = re.compile(r"\d{1,2}\.")

# Common abbreviations whose trailing period must NOT end a sentence.
_ABBREVIATIONS = frozenset(
    {
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "sr",
        "jr",
        "st",
        "mt",
        "etc",
        "vs",
        "fig",
        "figs",
        "eq",
        "eqs",
        "cf",
        "al",
        "inc",
        "ltd",
        "co",
        "corp",
        "dept",
        "univ",
        "jan",
        "feb",
        "mar",
        "apr",
        "jun",
        "jul",
        "aug",
        "sep",
        "sept",
        "oct",
        "nov",
        "dec",
        "no",
        "vol",
        "pp",
        "p",
        "ch",
        "sec",
        "art",
        "ed",
        "eds",
    }
)


def split_sentences(text: str) -> list[str]:
    """Split text into sentences.

    Rules:
      - A sentence ends at . ! ? followed by whitespace + capital/digit/quote.
      - Abbreviations ("Dr.", "etc.") do NOT end a sentence.
      - Numbered list markers ("1.", "2.") do NOT split — but sentences that
        merely *end* in a number ("The result is 5.") DO split.
    """
    if not text.strip():
        return []

    pieces: list[str] = []
    last_end = 0

    for m in _SENTENCE_END.finditer(text):
        tail = text[: m.start()].rstrip()
        word = re.search(r"([A-Za-z]+)\.$", tail)
        if word and word.group(1).lower() in _ABBREVIATIONS:
            continue

        # Only skip when the CURRENT sentence is itself a bare marker like
        # "1." or "12." A sentence like "The result is 5." is a real
        # sentence and must split (C3).
        current = text[last_end : m.start()].strip()
        if _LIST_MARKER.fullmatch(current):
            continue

        if current:
            pieces.append(current)
        last_end = m.end()

    remainder = text[last_end:].strip()
    if remainder:
        pieces.append(remainder)

    return pieces


class Chunker:
    """Sentence-aware chunker with deterministic chunk IDs.

    Design goals:
      * Never split mid-sentence (unless a single sentence is larger than
        chunk_size — then split at word boundaries as a last resort).
      * Preserve semantic overlap between adjacent chunks.
      * Treat tables as atomic units — splitting destroys their meaning, and
        table chunks are flagged with metadata["is_table"]=True.
      * Deterministic IDs: a retry of the same document MUST produce the same
        set of ChunkIds, so `save_batch` and `upsert` are idempotent (H5).
    """

    def __init__(self, chunk_size: int = 1500, overlap: int = 200):
        self.chunk_size = max(100, chunk_size)
        self.overlap = max(0, min(overlap, self.chunk_size // 3))

    def chunk(
        self,
        doc_id: DocumentId,
        doc_name: str,
        elements: list[ParsedElement],
        access_tags: list[str] | None = None,
    ) -> list[Chunk]:
        metadata_base: dict[str, Any] = {
            "doc_name": doc_name,
            "access_tags": list(access_tags or []),
            "is_table": False,
        }

        chunks: list[Chunk] = []

        for el in elements:
            if el.is_table:
                text = el.text.strip()
                if text:
                    md = dict(metadata_base)
                    md["is_table"] = True
                    chunks.append(
                        self._make_chunk(doc_id, text, el.page, el.section, md, len(chunks))
                    )
                continue

            sentences = split_sentences(el.text)
            if not sentences:
                continue

            for text in self._pack(sentences):
                chunks.append(
                    self._make_chunk(
                        doc_id,
                        text,
                        el.page,
                        el.section,
                        dict(metadata_base),
                        len(chunks),
                    )
                )

        return chunks

    # ------------------------------------------------------------------ #
    # Internals                                                          #
    # ------------------------------------------------------------------ #

    def _make_chunk(
        self,
        doc_id: DocumentId,
        text: str,
        page: int,
        section: str | None,
        metadata_base: dict[str, Any],
        index: int,
    ) -> Chunk:
        # Deterministic ID → idempotent re-ingestion (H5). Content can't change
        # for a given doc_id because checksum dedup blocks re-uploads of
        # different content, so hashing here is safe.
        digest = hashlib.sha256(f"{doc_id}|{page}|{index}|{text[:64]}".encode()).hexdigest()[:32]
        return Chunk(
            id=ChunkId(f"chunk_{digest}"),
            document_id=doc_id,
            text=text,
            page=page,
            section=section,
            metadata=dict(metadata_base),
        )

    def _pack(self, sentences: list[str]) -> list[str]:
        chunks: list[str] = []
        buffer: list[str] = []
        buffer_len = 0

        for sent in sentences:
            sent_len = len(sent)

            if sent_len > self.chunk_size:
                if buffer:
                    chunks.append(" ".join(buffer))
                    buffer, buffer_len = [], 0
                chunks.extend(self._split_oversized(sent))
                continue

            added = sent_len + (1 if buffer else 0)

            if buffer and buffer_len + added > self.chunk_size:
                chunks.append(" ".join(buffer))
                seed = self._tail_overlap(buffer)
                # H7: overlap must not push the new chunk over chunk_size.
                if seed:
                    candidate = [seed, sent]
                    candidate_len = len(seed) + 1 + sent_len
                    if candidate_len > self.chunk_size:
                        candidate = [sent]
                        candidate_len = sent_len
                else:
                    candidate = [sent]
                    candidate_len = sent_len
                buffer = candidate
                buffer_len = candidate_len
            else:
                buffer.append(sent)
                buffer_len += added

        if buffer:
            chunks.append(" ".join(buffer))

        return chunks

    def _split_oversized(self, text: str) -> list[str]:
        words = text.split()
        if not words:
            return []
        pieces: list[str] = []
        current: list[str] = []
        current_len = 0

        for word in words:
            wlen = len(word) + (1 if current else 0)
            if current and current_len + wlen > self.chunk_size:
                pieces.append(" ".join(current))
                current = [word]
                current_len = len(word)
            else:
                current.append(word)
                current_len += wlen

        if current:
            pieces.append(" ".join(current))

        return pieces

    def _tail_overlap(self, buffer: list[str]) -> str:
        if self.overlap == 0 or not buffer:
            return ""
        last = buffer[-1]
        if len(last) <= self.overlap:
            return last
        return ""
