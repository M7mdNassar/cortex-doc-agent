import structlog

from src.core.errors import AudioError
from src.domain.ports.speech_to_text import SpeechToText
from src.domain.value_objects.transcript import Transcript

logger = structlog.get_logger(__name__)


class SpeechRouter(SpeechToText):
    """Primary-then-fallback composition.

    Does **not** retry on ``AUDIO_NO_SPEECH`` or ``AUDIO_INVALID`` — those are
    properties of the *audio*, not of the engine, so the fallback would fail
    identically.
    """

    _NON_RETRYABLE = frozenset({"AUDIO_NO_SPEECH", "AUDIO_INVALID"})

    def __init__(self, primary: SpeechToText, fallback: SpeechToText) -> None:
        self.primary = primary
        self.fallback = fallback

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
    ) -> Transcript:
        try:
            return await self.primary.transcribe(audio_bytes, filename, content_type)
        except AudioError as e:
            if e.code in self._NON_RETRYABLE:
                raise
            logger.warning(f"Primary STT failed ({e.code}); trying fallback: {e.message}")
        except Exception as e:
            logger.warning(f"Primary STT crashed; trying fallback: {e}")

        try:
            return await self.fallback.transcribe(audio_bytes, filename, content_type)
        except Exception as e:
            logger.error(f"Fallback STT failed: {e}")
            raise AudioError(
                "TRANSCRIPTION_FAILED",
                "All speech-to-text engines failed",
                status_code=503,
            ) from e
