from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter


class _Block(BaseModel):
    model_config = {"extra": "forbid"}


class TextBlock(_Block):
    type: Literal["text"] = "text"
    markdown: str


class HeadingBlock(_Block):
    type: Literal["heading"] = "heading"
    level: Literal[1, 2, 3, 4]
    text: str


class ListBlock(_Block):
    type: Literal["list"] = "list"
    ordered: bool = False
    items: list[str]


class TableBlock(_Block):
    type: Literal["table"] = "table"
    headers: list[str]
    rows: list[list[str]]
    caption: str | None = None


class ChartBlock(_Block):
    type: Literal["chart"] = "chart"
    chart_type: Literal["bar", "line", "pie"]
    title: str
    labels: list[str]
    values: list[float]
    x_label: str | None = None
    y_label: str | None = None
    caption: str | None = None


class ImageBlock(_Block):
    type: Literal["image"] = "image"
    url: str
    caption: str | None = None
    width_percent: int = Field(default=100, ge=10, le=100)


class CalloutBlock(_Block):
    type: Literal["callout"] = "callout"
    style: Literal["info", "warning", "success", "error"]
    title: str
    body: str


class QuoteBlock(_Block):
    type: Literal["quote"] = "quote"
    text: str
    attribution: str | None = None


class CodeBlock(_Block):
    type: Literal["code"] = "code"
    language: str = "text"
    code: str


class PageBreakBlock(_Block):
    type: Literal["page_break"] = "page_break"


ContentBlock = Annotated[
    TextBlock
    | HeadingBlock
    | ListBlock
    | TableBlock
    | ChartBlock
    | ImageBlock
    | CalloutBlock
    | QuoteBlock
    | CodeBlock
    | PageBreakBlock,
    Field(discriminator="type"),
]


# TypeAdapter is the ONLY correct way to validate a bare Annotated-Union alias.
# Calling ContentBlock.model_validate(...) does not work — ContentBlock is a
# typing construct, not a class.
_BLOCK_ADAPTER: TypeAdapter[ContentBlock] = TypeAdapter(ContentBlock)


def validate_block(data: object) -> ContentBlock:
    """Validate a dict (or existing block instance) into a ContentBlock.

    Centralised here so callers never accidentally invoke ``model_validate``
    on the union alias.
    """
    return _BLOCK_ADAPTER.validate_python(data)
