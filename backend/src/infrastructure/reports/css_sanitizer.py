import re

_ALLOWED_PROPS_PREFIX = (
    "margin",
    "padding",
    "color",
    "background",
    "font",
    "text",
    "line-height",
    "letter-spacing",
    "border",
    "display",
    "page-break",
    "break",
    "width",
    "height",
    "top",
    "bottom",
    "left",
    "right",
    "position",
    "z-index",
    "opacity",
    "transform",
)
_FORBIDDEN = (
    re.compile(r"@import\b", re.IGNORECASE),
    re.compile(r"expression\s*\(", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"behavior\s*:", re.IGNORECASE),
    re.compile(r"url\s*\(\s*['\"]?(?!data:|/uploads/)", re.IGNORECASE),
    re.compile(r"position\s*:\s*fixed", re.IGNORECASE),
)


def sanitize_custom_css(css: str | None) -> str:
    """Reject CSS that could exfiltrate data or break WeasyPrint pagination."""
    if not css:
        return ""
    for pattern in _FORBIDDEN:
        if pattern.search(css):
            raise ValueError(f"Custom CSS contains a forbidden pattern: {pattern.pattern}")
    return css
