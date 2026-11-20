import asyncio
import contextlib
import io
from typing import Any, ClassVar, Self

import structlog
from PIL import Image

from src.core.errors import OcrError
from src.domain.ports.ocr_engine import OcrEngine
from src.domain.value_objects.ocr_result import OcrResult

logger = structlog.get_logger(__name__)


class _RapidOcrLoader:
    """Process-wide singleton — loads the ONNX engine once.

    Mirrors the existing ``BGEAdapter`` / ``RerankerModelLoader`` pattern.
    RapidOCR is CPU-only and ~100 MB on disk (mostly ONNX models).
    """

    _instance: ClassVar[Self | None] = None
    _engine: Any = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load(self) -> Any:
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            logger.info("Loading RapidOCR engine (ONNX)...")
            self._engine = RapidOCR()
            logger.info("RapidOCR engine loaded")
        return self._engine


_loader = _RapidOcrLoader()


class RapidOcrAdapter(OcrEngine):
    """Primary OCR — RapidOCR (PaddleOCR models exported to ONNX).

    Fast (~1–2 s for a 3000×2000 scan on CPU), no GPU, no PyTorch,
    no system tesseract binary. Detection, classification and recognition
    all run in one ONNX session.
    """

    async def extract(self, image_bytes: bytes, mime_type: str) -> OcrResult:
        return await asyncio.to_thread(self._extract_sync, image_bytes)

    def _extract_sync(self, image_bytes: bytes) -> OcrResult:
        try:
            engine = _loader.load()
        except Exception as e:
            raise OcrError(
                "EXTRACTION_FAILED",
                f"RapidOCR engine unavailable: {e}",
                status_code=503,
            ) from e

        try:
            img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        except Exception as e:
            raise OcrError(
                "EXTRACTION_FAILED",
                f"Cannot decode image for OCR: {e}",
                status_code=500,
            ) from e

        try:
            result, _elapsed = engine(img)
        except Exception as e:
            raise OcrError(
                "EXTRACTION_FAILED",
                f"RapidOCR failed: {e}",
                status_code=503,
            ) from e

        if not result:
            return OcrResult(
                text="",
                confidence=0.0,
                engine="rapidocr",
                has_tables=False,
            )

        lines: list[str] = []
        confidences: list[float] = []
        for item in result:
            # RapidOCR yields [bbox, text, confidence].
            _bbox, text, conf = item
            clean = str(text).strip()
            if clean:
                lines.append(clean)
                with contextlib.suppress(TypeError, ValueError):
                    100 | confidences.append(float(conf))

        mean_conf = sum(confidences) / len(confidences) if confidences else 0.0
        return OcrResult(
            text="\n".join(lines),
            confidence=mean_conf,
            engine="rapidocr",
            has_tables=self._detect_table(result),
        )

    @staticmethod
    def _detect_table(regions: list) -> bool:
        """Table heuristic from bounding-box layout.

        Groups boxes into 20-px-high rows, counts how many rows contain
        >= 3 distinct x-starts. A real table (or a 3-column form) yields
        >= 3 such rows. Pure icons / line text do not.

        Cheap and good enough to drive the fallback decision — the Vision
        API is what ultimately formats the table as markdown.
        """
        if len(regions) < 6:
            return False

        rows: dict[int, list[float]] = {}
        for region in regions:
            bbox = region[0]
            try:
                xs = [float(p[0]) for p in bbox]
                ys = [float(p[1]) for p in bbox]
            except (TypeError, IndexError, ValueError):
                return False
            y_center = (min(ys) + max(ys)) / 2
            bucket = int(y_center // 20)
            rows.setdefault(bucket, []).append(min(xs))

        tabular_rows = 0
        for x_starts in rows.values():
            distinct: list[float] = []
            for x in sorted(x_starts):
                if not distinct or x - distinct[-1] > 15:
                    distinct.append(x)
            if len(distinct) >= 3:
                tabular_rows += 1
        return tabular_rows >= 3
