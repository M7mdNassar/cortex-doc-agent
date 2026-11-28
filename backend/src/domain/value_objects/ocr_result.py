from dataclasses import dataclass


@dataclass
class OcrResult:
    """One page of OCR output.

    ``confidence`` is None when the engine doesn't expose one (Vision API).
    ``engine`` records which backend produced this result so failures can be
    debugged from logs alone (e.g. ``rapidocr`` vs ``groq_vision:llama-3.2-90b-vision-preview``).
    """

    text: str
    confidence: float | None
    engine: str
    has_tables: bool = False
    language: str | None = None
