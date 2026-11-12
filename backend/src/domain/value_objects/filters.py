"""Central schema for retrieval filters.

This module is the single source of truth for what filter keys the system
supports. Both the QueryRewriter (which tells the LLM what filters exist)
and the QdrantAdapter (which applies them) MUST reference these definitions.

If you ever need to add a new filter key:
1. Add it to FilterDict below.
2. That's it — QueryRewriter and QdrantAdapter pick it up automatically.
"""

from typing import Any, TypedDict


class FilterDict(TypedDict, total=False):
    """The allowed filter keys for hybrid search.

    All keys are optional. An empty dict means "no filtering — search everything".
    """

    doc_id: str  # Exact document ID, e.g. "doc_abc123"
    doc_name: str  # Single document filename, e.g. "report.pdf"
    doc_names: list[str]  # Multi-document filter, e.g. ["a.pdf", "b.pdf"]
    page: int  # Page number, e.g. 5
    access_tags: list[str]  # Permission tags, e.g. ["public", "finance"]


# Set of allowed keys, used for validation and logging.
ALLOWED_FILTER_KEYS: frozenset[str] = frozenset(FilterDict.__annotations__.keys())


def sanitize_filters(raw: Any) -> dict[str, Any]:
    """Drop unknown keys, empty values, and coerce types.

    Defends against a hallucinating LLM that invents filter keys or types.
    Returns a plain dict compatible with FilterDict.
    """
    if not isinstance(raw, dict):
        return {}

    clean: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in ALLOWED_FILTER_KEYS:
            continue
        if value is None or value == "" or value == []:
            continue

        if key == "page":
            try:
                clean[key] = int(value)
            except (TypeError, ValueError):
                continue
        elif key == "access_tags":
            if isinstance(value, list):
                tags = [str(t) for t in value if t]
                if tags:
                    clean[key] = tags
        elif key == "doc_names":
            if isinstance(value, list):
                names = [str(n).strip() for n in value if n and str(n).strip()]
                if names:
                    clean[key] = names
        else:
            clean[key] = str(value)

    return clean
