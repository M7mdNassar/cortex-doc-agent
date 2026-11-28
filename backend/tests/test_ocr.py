from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.errors import OcrError
from src.domain.value_objects.ocr_result import OcrResult
from src.infrastructure.ocr.router import OcrRouter
from src.infrastructure.parsers.image_parser import ImageParser


def _primary(text: str, confidence: float | None = 0.9, has_tables: bool = False) -> MagicMock:
    mock = MagicMock()
    mock.extract = AsyncMock(
        return_value=OcrResult(
            text=text,
            confidence=confidence,
            engine="rapidocr",
            has_tables=has_tables,
        )
    )
    return mock


def _fallback(text: str, has_tables: bool = False) -> MagicMock:
    mock = MagicMock()
    mock.extract = AsyncMock(
        return_value=OcrResult(
            text=text,
            confidence=None,
            engine="groq_vision:test",
            has_tables=has_tables,
        )
    )
    return mock


# ---------------------------------------------------------------------- #
# Router behavior                                                        #
# ---------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_router_primary_only_when_confident():
    primary = _primary("clean printed text", confidence=0.95)
    fallback = MagicMock()
    fallback.extract = AsyncMock()

    router = OcrRouter(primary=primary, fallback=fallback)
    result = await router.extract(b"img", "image/png")

    assert result.text == "clean printed text"
    assert result.engine == "rapidocr"
    fallback.extract.assert_not_awaited()


@pytest.mark.asyncio
async def test_router_falls_back_on_low_confidence():
    primary = _primary("blurry", confidence=0.4)
    fallback = _fallback("vision produced a substantially longer and clearer transcript")

    router = OcrRouter(primary=primary, fallback=fallback)
    result = await router.extract(b"img", "image/png")

    assert "vision" in result.text
    fallback.extract.assert_awaited_once()


@pytest.mark.asyncio
async def test_router_falls_back_on_empty_primary():
    primary = _primary("")
    fallback = _fallback("vision text")

    router = OcrRouter(primary=primary, fallback=fallback)
    result = await router.extract(b"img", "image/png")

    assert result.text == "vision text"


@pytest.mark.asyncio
async def test_router_falls_back_on_table_without_markdown():
    # RapidOCR detected a table but produced plain text (no pipes) —
    # Vision must reformat it as a markdown table.
    primary = _primary(
        "Name Age City\nAlice 30 NYC",
        confidence=0.9,
        has_tables=True,
    )
    fallback = _fallback(
        "| Name | Age | City |\n| --- | --- | --- |\n| Alice | 30 | NYC |",
        has_tables=True,
    )

    router = OcrRouter(primary=primary, fallback=fallback)
    result = await router.extract(b"img", "image/png")

    assert "|" in result.text
    assert result.has_tables is True


@pytest.mark.asyncio
async def test_router_does_not_retry_on_invalid_image():
    primary = MagicMock()
    primary.extract = AsyncMock(side_effect=OcrError("INVALID_IMAGE", "bad bytes", 400))
    fallback = MagicMock()
    fallback.extract = AsyncMock()

    router = OcrRouter(primary=primary, fallback=fallback)

    with pytest.raises(OcrError) as exc:
        await router.extract(b"img", "image/png")
    assert exc.value.code == "OCR_INVALID_IMAGE"
    fallback.extract.assert_not_awaited()


@pytest.mark.asyncio
async def test_router_keeps_primary_if_fallback_fails():
    primary = _primary("primary text", confidence=0.4)
    fallback = MagicMock()
    fallback.extract = AsyncMock(side_effect=RuntimeError("groq down"))

    router = OcrRouter(primary=primary, fallback=fallback)
    result = await router.extract(b"img", "image/png")

    assert result.text == "primary text"
    assert result.engine == "rapidocr"


@pytest.mark.asyncio
async def test_router_returns_503_when_both_fail():
    primary = MagicMock()
    primary.extract = AsyncMock(side_effect=RuntimeError("rapid down"))
    fallback = MagicMock()
    fallback.extract = AsyncMock(side_effect=RuntimeError("groq down"))

    router = OcrRouter(primary=primary, fallback=fallback)

    with pytest.raises(OcrError) as exc:
        await router.extract(b"img", "image/png")
    assert exc.value.code == "OCR_EXTRACTION_FAILED"
    assert exc.value.status_code == 503


# ---------------------------------------------------------------------- #
# ImageParser integration                                                #
# ---------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_image_parser_raises_no_text_when_blank():
    prep_mock = MagicMock()
    prep_mock.image_bytes = b"fake"
    prep_mock.mime_type = "image/png"
    prep_mock.page = 1
    prep_mock.original_size = (200, 200)

    preprocessor = MagicMock()
    preprocessor.preprocess = AsyncMock(return_value=[prep_mock])

    ocr = MagicMock()
    ocr.extract = AsyncMock(return_value=OcrResult(text="", confidence=0.0, engine="rapidocr"))

    parser = ImageParser(preprocessor=preprocessor, ocr=ocr)

    with pytest.raises(OcrError) as exc:
        await parser.parse(Path("/tmp/x.png"))
    assert exc.value.code == "OCR_NO_TEXT"
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_image_parser_returns_parsed_elements():
    prep_mock = MagicMock()
    prep_mock.image_bytes = b"fake"
    prep_mock.mime_type = "image/png"
    prep_mock.page = 1
    prep_mock.original_size = (200, 200)

    preprocessor = MagicMock()
    preprocessor.preprocess = AsyncMock(return_value=[prep_mock])

    ocr = MagicMock()
    ocr.extract = AsyncMock(
        return_value=OcrResult(
            text="Hello, world!",
            confidence=0.95,
            engine="rapidocr",
        )
    )

    parser = ImageParser(preprocessor=preprocessor, ocr=ocr)
    elements = await parser.parse(Path("/tmp/x.png"))

    assert len(elements) == 1
    assert elements[0].text == "Hello, world!"
    assert elements[0].page == 1
    assert elements[0].is_table is False


@pytest.mark.asyncio
async def test_image_parser_marks_tables():
    prep_mock = MagicMock()
    prep_mock.image_bytes = b"fake"
    prep_mock.mime_type = "image/png"
    prep_mock.page = 1
    prep_mock.original_size = (200, 200)

    preprocessor = MagicMock()
    preprocessor.preprocess = AsyncMock(return_value=[prep_mock])

    ocr = MagicMock()
    ocr.extract = AsyncMock(
        return_value=OcrResult(
            text="| A | B |\n| --- | --- |\n| 1 | 2 |",
            confidence=None,
            engine="groq_vision",
            has_tables=True,
        )
    )

    parser = ImageParser(preprocessor=preprocessor, ocr=ocr)
    elements = await parser.parse(Path("/tmp/x.png"))

    assert len(elements) == 1
    assert elements[0].is_table is True


@pytest.mark.asyncio
async def test_image_parser_handles_multipage_tiff():
    preps = []
    for page in (1, 2, 3):
        prep = MagicMock()
        prep.image_bytes = f"page{page}".encode()
        prep.mime_type = "image/png"
        prep.page = page
        prep.original_size = (200, 200)
        preps.append(prep)

    preprocessor = MagicMock()
    preprocessor.preprocess = AsyncMock(return_value=preps)

    ocr = MagicMock()
    ocr.extract = AsyncMock(
        side_effect=[
            OcrResult(text=f"text page {p}", confidence=0.9, engine="rapidocr") for p in (1, 2, 3)
        ]
    )

    parser = ImageParser(preprocessor=preprocessor, ocr=ocr)
    elements = await parser.parse(Path("/tmp/x.tiff"))

    assert [e.page for e in elements] == [1, 2, 3]
    assert [e.text for e in elements] == ["text page 1", "text page 2", "text page 3"]
