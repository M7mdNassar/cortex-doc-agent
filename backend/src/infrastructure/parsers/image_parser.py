from pathlib import Path

import structlog

from src.core.errors import OcrError
from src.domain.ports.parser import DocumentParser
from src.domain.value_objects.parsed_element import ParsedElement
from src.infrastructure.ocr.image_preprocessor import ImagePreprocessor
from src.infrastructure.ocr.providers import (
    get_image_preprocessor,
    get_ocr_router,
)
from src.infrastructure.ocr.router import OcrRouter

logger = structlog.get_logger(__name__)

IMAGE_EXTENSIONS: frozenset[str] = frozenset({"png", "jpg", "jpeg", "webp", "tiff", "tif", "bmp"})


class ImageParser(DocumentParser):
    """Extract text from images and feed it into the existing pipeline.

    Each image becomes one or more ``ParsedElement`` objects — the same
    shape PDFs and DOCX produce — so Chunker, Embedder, Qdrant, citations
    and verification all work without any image-specific code.

    **Lazy init**: ``ParserFactory`` is constructed at import time, and we
    do not want to load the 100 MB ONNX model in the API process when the
    first request is a chat. Providers are resolved on first ``parse()``,
    which only the Celery worker calls.
    """

    def __init__(
        self,
        preprocessor: ImagePreprocessor | None = None,
        ocr: OcrRouter | None = None,
    ):
        self._preprocessor = preprocessor
        self._ocr = ocr

    @property
    def preprocessor(self) -> ImagePreprocessor:
        if self._preprocessor is None:
            self._preprocessor = get_image_preprocessor()
        return self._preprocessor

    @property
    def ocr(self) -> OcrRouter:
        if self._ocr is None:
            self._ocr = get_ocr_router()
        return self._ocr

    def supports(self, file_type: str) -> bool:
        return file_type.lower() in IMAGE_EXTENSIONS

    async def parse(self, file_path: Path) -> list[ParsedElement]:
        prepared = await self.preprocessor.preprocess(file_path)

        elements: list[ParsedElement] = []
        for prep in prepared:
            result = await self.ocr.extract(prep.image_bytes, prep.mime_type)
            if not result.text.strip():
                logger.info(f"Skipping page {prep.page}: no text detected (engine={result.engine})")
                continue
            logger.info(
                f"OCR page {prep.page}: {len(result.text)} chars, "
                f"confidence={result.confidence}, "
                f"tables={result.has_tables}, engine={result.engine}"
            )
            elements.append(
                ParsedElement(
                    text=result.text,
                    page=prep.page,
                    is_table=result.has_tables,
                )
            )

        if not elements:
            raise OcrError(
                "NO_TEXT",
                "No text could be extracted from this image. "
                "It may be blank, or contain only non-text content "
                "(charts, photos, logos).",
                status_code=422,
            )

        return elements
