from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

ALLOWED_FONTS: frozenset[str] = frozenset(
    {
        "Inter",
        "Open Sans",
        "Lato",
        "Noto Sans",
        "Noto Serif",
        "JetBrains Mono",
        "Fira Code",
    }
)

ALLOWED_TEMPLATES = (
    "academic",
    "business",
    "technical",
    "executive",
    "legal",
)
ALLOWED_PAGE_SIZES = ("A4", "Letter", "Legal")


def _hex_or_raise(value: str) -> str:
    if not (len(value) == 7 and value.startswith("#")):
        raise ValueError(f"Color must be #RRGGBB, got {value!r}")
    try:
        int(value[1:], 16)
    except ValueError as e:
        raise ValueError(f"Invalid hex color {value!r}") from e
    return value.lower()


def _luminance(hex_color: str) -> float:
    """WCAG relative luminance. Used for AA contrast validation."""
    r, g, b = (int(hex_color[i : i + 2], 16) / 255.0 for i in (1, 3, 5))

    def _linearize(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


class FontChoice(BaseModel):
    model_config = {"extra": "forbid"}

    family: str
    size_pt: float = Field(ge=7, le=72)
    weight: Literal["normal", "bold"] = "normal"
    color: str
    line_height: float = Field(default=1.5, ge=1.0, le=2.5)

    @field_validator("family")
    @classmethod
    def _check_family(cls, v: str) -> str:
        if v not in ALLOWED_FONTS:
            raise ValueError(f"Font {v!r} is not available. Allowed: {sorted(ALLOWED_FONTS)}")
        return v

    @field_validator("color")
    @classmethod
    def _check_color(cls, v: str) -> str:
        return _hex_or_raise(v)


class MarginsSpec(BaseModel):
    model_config = {"extra": "forbid"}
    top: float = Field(ge=10, le=50)
    right: float = Field(ge=10, le=50)
    bottom: float = Field(ge=10, le=50)
    left: float = Field(ge=10, le=50)


class SpacingSpec(BaseModel):
    model_config = {"extra": "forbid"}
    paragraph: float = Field(default=8, ge=0, le=40)
    section: float = Field(default=16, ge=0, le=60)
    heading_above: float = Field(default=12, ge=0, le=40)
    heading_below: float = Field(default=8, ge=0, le=40)


class CoverPageSpec(BaseModel):
    model_config = {"extra": "forbid"}
    enabled: bool = True
    layout: Literal["centered", "left"] = "centered"


class HeaderFooterSpec(BaseModel):
    model_config = {"extra": "forbid"}
    enabled: bool = True
    text_left: str | None = None
    text_center: str | None = None
    text_right: str | None = None
    show_page_numbers: bool = False


class DesignSpec(BaseModel):
    model_config = {"extra": "forbid"}

    template: Literal["academic", "business", "technical", "executive", "legal"] = "business"
    page_size: Literal["A4", "Letter", "Legal"] = "A4"
    orientation: Literal["portrait", "landscape"] = "portrait"
    margins_mm: MarginsSpec
    fonts: dict[
        Literal["body", "h1", "h2", "h3", "h4", "caption", "code", "footer"],
        FontChoice,
    ]
    colors: dict[
        Literal["primary", "secondary", "accent", "text", "background", "muted", "border"],
        str,
    ]
    spacing: SpacingSpec = Field(default_factory=SpacingSpec)
    cover_page: CoverPageSpec = Field(default_factory=CoverPageSpec)
    header: HeaderFooterSpec = Field(default_factory=HeaderFooterSpec)
    footer: HeaderFooterSpec = Field(default_factory=HeaderFooterSpec)
    table_of_contents: bool = True
    custom_css: str | None = Field(default=None, max_length=5000)

    @field_validator("colors")
    @classmethod
    def _check_colors(cls, v: dict[str, str]) -> dict[str, str]:
        return {k: _hex_or_raise(c) for k, c in v.items()}

    @model_validator(mode="after")
    def _check_contrast(self) -> "DesignSpec":
        # Text on background must meet WCAG AA (4.5:1) for normal-size text.
        ratio = _contrast(self.colors["text"], self.colors["background"])
        if ratio < 4.5:
            raise ValueError(
                f"Text/background contrast {ratio:.2f}:1 is below WCAG AA (4.5:1). "
                f"Darken text or lighten background."
            )
        # Headings on background too.
        for key in ("h1", "h2", "h3", "h4"):
            hcolor = self.fonts[key].color
            ratio = _contrast(hcolor, self.colors["background"])
            if ratio < 3.0:
                raise ValueError(
                    f"Heading {key} contrast {ratio:.2f}:1 is below WCAG AA-large (3:1)."
                )
        return self


def default_spec(template: str) -> DesignSpec:
    """Fallback spec if DesignAgent fails. Every template maps to a real spec."""
    base = {
        "academic": {
            "body_font": "Noto Serif",
            "head_font": "Noto Serif",
            "primary": "#1a3a5c",
            "accent": "#7a3e2b",
        },
        "business": {
            "body_font": "Inter",
            "head_font": "Inter",
            "primary": "#1e40af",
            "accent": "#0ea5e9",
        },
        "technical": {
            "body_font": "Inter",
            "head_font": "Inter",
            "primary": "#0f172a",
            "accent": "#3b82f6",
        },
        "executive": {
            "body_font": "Lato",
            "head_font": "Lato",
            "primary": "#111827",
            "accent": "#dc2626",
        },
        "legal": {
            "body_font": "Noto Serif",
            "head_font": "Noto Serif",
            "primary": "#1f2937",
            "accent": "#4b5563",
        },
    }.get(
        template,
        {"body_font": "Inter", "head_font": "Inter", "primary": "#1e40af", "accent": "#0ea5e9"},
    )

    def _font(family: str, size: float, weight: str = "normal") -> dict:
        return {
            "family": family,
            "size_pt": size,
            "weight": weight,
            "color": "#1a1a1a",
            "line_height": 1.5,
        }

    return DesignSpec(
        template=template,  # type: ignore[arg-type]
        page_size="A4",
        orientation="portrait",
        margins_mm=MarginsSpec(top=22, right=20, bottom=22, left=20),
        fonts={
            "body": FontChoice(**_font(base["body_font"], 11)),
            "h1": FontChoice(**_font(base["head_font"], 22, "bold")),
            "h2": FontChoice(**_font(base["head_font"], 16, "bold")),
            "h3": FontChoice(**_font(base["head_font"], 13, "bold")),
            "h4": FontChoice(**_font(base["head_font"], 11.5, "bold")),
            "caption": FontChoice(**_font(base["body_font"], 9)),
            "code": FontChoice(
                family="JetBrains Mono",
                size_pt=9.5,
                weight="normal",
                color="#1a1a1a",
                line_height=1.4,
            ),
            "footer": FontChoice(**_font(base["body_font"], 8.5)),
        },
        colors={
            "primary": base["primary"],
            "secondary": "#475569",
            "accent": base["accent"],
            "text": "#1a1a1a",
            "background": "#ffffff",
            "muted": "#64748b",
            "border": "#e2e8f0",
        },
        table_of_contents=True,
    )
