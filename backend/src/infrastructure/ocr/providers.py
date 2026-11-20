from functools import lru_cache

from src.core.config import settings
from src.infrastructure.ocr.groq_vision import GroqVisionAdapter
from src.infrastructure.ocr.image_preprocessor import ImagePreprocessor
from src.infrastructure.ocr.rapid_ocr import RapidOcrAdapter
from src.infrastructure.ocr.router import OcrRouter


@lru_cache
def get_image_preprocessor() -> ImagePreprocessor:
    return ImagePreprocessor()


@lru_cache
def get_ocr_router() -> OcrRouter:
    primary = RapidOcrAdapter()
    fallback = GroqVisionAdapter() if settings.OCR_VISION_ENABLED else None
    return OcrRouter(primary=primary, fallback=fallback)
