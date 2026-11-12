from src.domain.entities.chunk import Chunk


class ContextSelector:
    """Maximal Marginal Relevance with real reranker scores.

    Balances relevance (from the cross-encoder reranker) against diversity
    (Jaccard overlap with already-selected chunks). Previously the relevance
    term was a hard-coded 1.0, which reduced the selector to pure diversity
    maximization and could drop the 2nd-most-relevant chunk.
    """

    def __init__(self, max_chunks: int = 5, lambda_param: float = 0.7):
        self.max_chunks = max_chunks
        self.lambda_param = lambda_param

    def select(self, scored: list[tuple[Chunk, float]]) -> list[Chunk]:
        if not scored:
            return []

        # Normalize reranker scores to [0, 1] so lambda_param is meaningful.
        raw_scores = [s for _, s in scored]
        lo, hi = min(raw_scores), max(raw_scores)
        span = max(hi - lo, 1e-9)
        relevance = {id(c): (s - lo) / span for c, s in scored}

        selected: list[Chunk] = [scored[0][0]]
        candidates: list[Chunk] = [c for c, _ in scored[1:]]

        while len(selected) < self.max_chunks and candidates:
            best_chunk: Chunk | None = None
            best_score = -1e9

            for cand in candidates:
                max_overlap = max(
                    (self._jaccard(cand.text, sel.text) for sel in selected),
                    default=0.0,
                )
                score = (
                    self.lambda_param * relevance[id(cand)]
                    - (1 - self.lambda_param) * max_overlap
                )
                if score > best_score:
                    best_score = score
                    best_chunk = cand

            if best_chunk is None:
                break
            selected.append(best_chunk)
            candidates.remove(best_chunk)

        # Final dedup pass — identical text (very common with PDF text+table
        # duplicates) should appear once in the final context.
        seen: set[str] = set()
        result: list[Chunk] = []
        for chunk in selected:
            key = chunk.text[:200]
            if key in seen:
                continue
            seen.add(key)
            result.append(chunk)

        return result

    @staticmethod
    def _jaccard(a: str, b: str) -> float:
        sa = set(a.lower().split())
        sb = set(b.lower().split())
        if not sa or not sb:
            return 0.0
        return len(sa & sb) / len(sa | sb)
