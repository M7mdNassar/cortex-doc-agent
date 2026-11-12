from typing import Any, TypedDict


class FilterDict(TypedDict, total=False):
    doc_id: str
    doc_name: str
    doc_names: list[str]
    page: int
    access_tags: list[str]


ALLOWED_FILTER_KEYS: frozenset[str] = frozenset(FilterDict.__annotations__.keys())


def sanitize_filters(raw: Any) -> dict[str, Any]:
    """Drop unknown keys, empty values, and coerce types."""
    if not isinstance(raw, dict):
        return {}

    clean: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in ALLOWED_FILTER_KEYS:
            continue
        sanitized = _sanitize_value(key, value)
        if sanitized is not None:
            clean[key] = sanitized

    return clean


def _sanitize_value(key: str, value: Any) -> Any:
    if value is None or value == "" or value == []:
        return None

    if key == "page":
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    if key == "access_tags" or key == "doc_names":
        if isinstance(value, list):
            items = [str(v).strip() for v in value if v and str(v).strip()]
            return items if items else None
        return None

    return str(value)
