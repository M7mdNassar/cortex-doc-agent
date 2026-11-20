from typing import Protocol

from ..value_objects.ocr_result import OcrResult


class OcrEngine(Protocol):
    async def extract(self, image_bytes: bytes, mime_type: str) -> OcrResult: ...
