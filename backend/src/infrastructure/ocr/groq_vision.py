import base64
import re

import structlog
from groq import AsyncGroq

from src.core.config import settings
from src.core.errors import OcrError
from src.domain.ports.ocr_engine import OcrEngine
from src.domain.value_objects.ocr_result import OcrResult
from src.infrastructure.llm.retry import async_retry

logger = structlog.get_logger(__name__)

# Qwen (and similar reasoning models) emit these wrappers. Strip them so
# downstream chunking sees clean text.
_REASONING_BLOCK = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", re.DOTALL | re.IGNORECASE)
_CODE_FENCE = re.compile(r"^```(?:markdown|md|text)?\s*|\s*```$", re.MULTILINE)


class GroqVisionAdapter(OcrEngine):
    """Fallback OCR via a Groq vision model (currently qwen/qwen3.8-27b).

    Handles what traditional OCR fundamentally cannot:
      * handwriting
      * tables (returns proper markdown)
      * charts, formulas, non-standard layouts
      * low-contrast or heavily skewed scans that defeat box detectors

    Only invoked when the primary path is weak (low confidence, empty, or
    detected a table that RapidOCR cannot format).
    """

    PROMPT = (
        "You are an OCR engine. Extract every piece of text from this image.\n"
        "\n"
        "Rules:\n"
        "- Preserve original line breaks and reading order.\n"
        "- Tables MUST be formatted as GitHub-flavoured markdown with a "
        "header separator row: |---|---|\n"
        "- Handwriting: transcribe faithfully.\n"
        "- Formulas: render in plain text (no LaTeX).\n"
        "- Non-text-only images (photos, logos, icons): return an empty "
        "string.\n"
        "- Do NOT add commentary, explanation, preamble, or code fences.\n"
        "- Do NOT include your reasoning. Output only the extracted text."
    )

    def __init__(self) -> None:
        self.client = AsyncGroq(api_key=settings.GROQ_API_KEY)
        self.model = settings.GROQ_VISION_MODEL

    async def extract(self, image_bytes: bytes, mime_type: str) -> OcrResult:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        try:
            response = await self._call(b64, mime_type)
        except Exception as e:
            raise OcrError(
                "VISION_FAILED",
                f"Groq Vision OCR failed: {e}",
                status_code=503,
            ) from e

        raw = (response.choices[0].message.content or "").strip()
        text = self._clean_output(raw)
        has_tables = self._looks_like_markdown_table(text)
        return OcrResult(
            text=text,
            confidence=None,
            engine=f"groq_vision:{self.model}",
            has_tables=has_tables,
        )

    @async_retry(max_attempts=2, base_delay=1.0)
    async def _call(self, b64: str, mime_type: str) -> object:
        return await self.client.chat.completions.create(
            model=self.model,
            temperature=0.0,
            max_tokens=8192,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": self.PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{b64}",
                            },
                        },
                    ],
                }
            ],
        )

    @staticmethod
    def _clean_output(text: str) -> str:
        """Strip reasoning traces and code fences that reasoning models emit."""
        text = _REASONING_BLOCK.sub("", text)
        # Only strip fences if the ENTIRE response is fenced — otherwise we'd
        # eat legitimate backticks that were part of the image content.
        stripped = text.strip()
        if stripped.startswith("```") and stripped.endswith("```"):
            stripped = _CODE_FENCE.sub("", stripped).strip()
        return stripped

    @staticmethod
    def _looks_like_markdown_table(text: str) -> bool:
        if "|---" in text or "| ---" in text or "|:--" in text:
            return True
        lines = [ln for ln in text.splitlines() if "|" in ln]
        return len(lines) >= 3
