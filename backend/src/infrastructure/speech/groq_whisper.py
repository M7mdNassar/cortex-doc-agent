import structlog
from groq import AsyncGroq

from src.core.config import settings
from src.core.errors import AudioError
from src.domain.ports.speech_to_text import SpeechToText
from src.domain.value_objects.transcript import Transcript
from src.infrastructure.llm.retry import async_retry

logger = structlog.get_logger(__name__)


class GroqWhisperAdapter(SpeechToText):
    """Primary STT — Groq-hosted Whisper-large-v3 (free tier).

    Uses ``verbose_json`` so we get language + duration back without a second
    round-trip. Retries only on transient errors (401/429/5xx are handled by
    the H3-fixed ``async_retry``). The Groq SDK accepts the original webm
    bytes directly, so no conversion is needed on the primary path.
    """

    def __init__(self) -> None:
        self.client = AsyncGroq(api_key=settings.GROQ_API_KEY)
        self.model = settings.GROQ_STT_MODEL

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
    ) -> Transcript:
        # Strip codec params — Groq accepts "audio/webm", not "audio/webm;codecs=opus".
        base_type = (content_type or "audio/webm").split(";")[0].strip()
        try:
            response = await self._call(audio_bytes, filename, base_type)
        except Exception as e:
            raise AudioError(
                "TRANSCRIPTION_FAILED",
                f"Groq STT failed: {e}",
                status_code=503,
            ) from e

        text = (getattr(response, "text", "") or "").strip()
        if not text:
            raise AudioError("NO_SPEECH", "Groq returned empty transcript")

        return Transcript(
            text=text,
            language=getattr(response, "language", None),
            duration_s=float(getattr(response, "duration", 0.0) or 0.0),
            engine=f"groq:{self.model}",
        )

    @async_retry(max_attempts=2, base_delay=1.0)
    async def _call(self, audio_bytes: bytes, filename: str, base_type: str):
        return await self.client.audio.transcriptions.create(
            file=(filename, audio_bytes, base_type),
            model=self.model,
            response_format="verbose_json",
            temperature=0.0,
        )
