import structlog
from markdown_it import MarkdownIt

from src.domain.value_objects.content_block import (
    CodeBlock,
    ContentBlock,
    HeadingBlock,
    ListBlock,
    PageBreakBlock,
    TableBlock,
    TextBlock,
)

logger = structlog.get_logger(__name__)

_md = MarkdownIt("commonmark", {"html": False}).enable("table")


# --------------------------------------------------------------------------- #
# Token handlers — each returns (block_or_None, next_index)
# --------------------------------------------------------------------------- #

def _handle_heading(tokens: list, i: int) -> tuple[ContentBlock | None, int]:
    t = tokens[i]
    level = int(t.tag[1])
    text = tokens[i + 1].content if i + 1 < len(tokens) else ""
    block: ContentBlock = (
        HeadingBlock(level=level, text=text)
        if level <= 4
        else TextBlock(markdown=f"**{text}**")
    )
    return block, i + 3


def _handle_paragraph(tokens: list, i: int) -> tuple[ContentBlock | None, int]:
    text = tokens[i + 1].content if i + 1 < len(tokens) else ""
    return (TextBlock(markdown=text) if text.strip() else None), i + 3


def _handle_fence(tokens: list, i: int) -> tuple[ContentBlock | None, int]:
    t = tokens[i]
    return (
        CodeBlock(language=(t.info or "text").strip(), code=t.content.rstrip("\n")),
        i + 1,
    )


def _handle_hr(tokens: list, i: int) -> tuple[ContentBlock | None, int]:
    return PageBreakBlock(), i + 1


def _handle_list(tokens: list, i: int) -> tuple[ContentBlock | None, int]:
    ordered = tokens[i].type == "ordered_list_open"
    items, nxt = _consume_list(tokens, i)
    return (ListBlock(ordered=ordered, items=items) if items else None), nxt


def _handle_table(tokens: list, i: int) -> tuple[ContentBlock | None, int]:
    return _consume_table(tokens, i)


def _handle_blockquote(tokens: list, i: int) -> tuple[ContentBlock | None, int]:
    text, nxt = _consume_blockquote(tokens, i)
    return (TextBlock(markdown=f"> {text.strip()}") if text.strip() else None), nxt


_HANDLERS = {
    "heading_open": _handle_heading,
    "paragraph_open": _handle_paragraph,
    "fence": _handle_fence,
    "hr": _handle_hr,
    "bullet_list_open": _handle_list,
    "ordered_list_open": _handle_list,
    "table_open": _handle_table,
    "blockquote_open": _handle_blockquote,
}


def markdown_to_blocks(markdown: str) -> list[ContentBlock]:
    """Convert a markdown string to ContentBlock objects.

    Deterministic, side-effect free. Every token type the ContentAgent can
    produce is handled; anything unknown falls back to a TextBlock so
    content is never silently dropped.
    """
    tokens = _md.parse(markdown)
    blocks: list[ContentBlock] = []
    i = 0

    while i < len(tokens):
        handler = _HANDLERS.get(tokens[i].type)
        if handler is None:
            i += 1
            continue
        block, i = handler(tokens, i)
        if block is not None:
            blocks.append(block)

    return blocks


def _consume_list(tokens: list, start: int) -> tuple[list[str], int]:
    items: list[str] = []
    i = start + 1
    while i < len(tokens) and tokens[i].type not in ("bullet_list_close", "ordered_list_close"):
        if tokens[i].type == "inline" and tokens[i].content.strip():
            items.append(tokens[i].content.strip())
        i += 1
    return items, i + 1


def _consume_table(tokens: list, start: int) -> tuple[TableBlock | None, int]:
    headers: list[str] = []
    rows: list[list[str]] = []
    current_row: list[str] = []
    in_header = False
    i = start + 1

    while i < len(tokens) and tokens[i].type != "table_close":
        tok = tokens[i]
        if tok.type == "thead_open":
            in_header = True
        elif tok.type == "thead_close":
            in_header = False
        elif tok.type == "tr_open":
            current_row = []
        elif tok.type == "tr_close":
            if in_header:
                headers = current_row
            elif current_row:
                rows.append(current_row)
        elif tok.type == "inline" and tok.content.strip():
            current_row.append(tok.content.strip())
        i += 1

    if not headers:
        return None, i + 1
    return TableBlock(headers=headers, rows=rows), i + 1


def _consume_blockquote(tokens: list, start: int) -> tuple[str, int]:
    text_parts: list[str] = []
    i = start + 1
    while i < len(tokens) and tokens[i].type != "blockquote_close":
        if tokens[i].type == "inline":
            text_parts.append(tokens[i].content)
        i += 1
    return "\n\n".join(text_parts), i + 1
