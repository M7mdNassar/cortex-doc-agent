import structlog

from src.core.config import settings
from src.core.errors import OcrError
from src.domain.ports.ocr_engine import OcrEngine
from src.domain.value_objects.ocr_result import OcrResult

logger = structlog.get_logger(__name__)


class OcrRouter(OcrEngine):
    """Primary-then-fallback composition.

    Fallback triggers on:
      * Primary returned empty text.
      * Primary's mean confidence is below ``OCR_CONFIDENCE_THRESHOLD``.
      * Primary detected a tabular layout but produced no markdown table
        (RapidOCR never does — Vision reformats it).
      * Primary raised an exception.

    Errors that describe the *input* (not the engine) are never retried:
      * ``OCR_INVALID_IMAGE``
      * ``OCR_TOO_SMALL``
      * ``OCR_TOO_MANY_PAGES``
    """

    _NON_RETRYABLE = frozenset({"OCR_INVALID_IMAGE", "OCR_TOO_SMALL", "OCR_TOO_MANY_PAGES"})

    def __init__(self, primary: OcrEngine, fallback: OcrEngine | None) -> None:
        self.primary = primary
        # Disabling the fallback via settings must short-circuit cleanly.
        self.fallback = fallback if settings.OCR_VISION_ENABLED else None

    async def extract(self, image_bytes: bytes, mime_type: str) -> OcrResult:
        try:
            primary_result = await self.primary.extract(image_bytes, mime_type)
        except OcrError as e:
            if e.code in self._NON_RETRYABLE:
                raise
            logger.warning(f"Primary OCR failed ({e.code}); trying fallback: {e.message}")
            return await self._run_fallback_or_raise(image_bytes, mime_type)
        except Exception as e:
            logger.warning(f"Primary OCR crashed; trying fallback: {e}")
            return await self._run_fallback_or_raise(image_bytes, mime_type)

        if not self._needs_fallback(primary_result):
            return primary_result

        logger.info(
            f"OCR fallback triggered "
            f"(text_len={len(primary_result.text)}, "
            f"conf={primary_result.confidence}, "
            f"tables={primary_result.has_tables})"
        )
        assert self.fallback is not None  # guaranteed by _needs_fallback
        try:
            fallback_result = await self.fallback.extract(image_bytes, mime_type)
        except Exception as e:
            logger.warning(f"Fallback OCR failed; keeping primary: {e}")
            return primary_result

        return self._merge(primary_result, fallback_result)

    # ------------------------------------------------------------------ #
    # Internals                                                          #
    # ------------------------------------------------------------------ #

    def _needs_fallback(self, result: OcrResult) -> bool:
        if self.fallback is None:
            return False
        if not result.text.strip():
            return True
        if result.confidence is not None and result.confidence < settings.OCR_CONFIDENCE_THRESHOLD:
            return True
        # RapidOCR never emits markdown tables — if it flagged a tabular
        # layout, Vision is required for TableExtractor/DataAnalysis to work.
        return bool(result.has_tables and "|" not in result.text)

    @staticmethod
    def _merge(primary: OcrResult, fallback: OcrResult) -> OcrResult:
        """Prefer the more useful of the two results.

        Vision wins when:
          * it produced markdown tables the primary cannot, OR
          * it produced substantially more text (>20 % more).

        RapidOCR wins otherwise — its line-by-line output is cleaner than
        Vision's occasional prose additions.
        """
        if fallback.has_tables and not primary.has_tables:
            return fallback
        if len(fallback.text) > len(primary.text) * 1.2:
            return fallback
        return primary

    async def _run_fallback_or_raise(
            self, image_bytes: bytes, mime_type: str
    ) -> OcrResult:
        """Call the fallback; translate any failure into OcrError(503)."""
        try:
            return await self.fallback.extract(image_bytes, mime_type)
        except OcrError:
            # Preserve structured errors (e.g. OCR_INVALID_IMAGE) as-is.
            raise
        except Exception as exc:
            logger.error("Fallback OCR crashed too", error=str(exc))
            raise OcrError(
                code="EXTRACTION_FAILED",
                message="Both OCR engines failed to extract text",
                status_code=503,
            ) from exc
