import structlog

from src.core.config import settings
from src.core.errors import AudioError
from src.domain.ports.speech_to_text import SpeechToText
from src.domain.value_objects.transcript import Transcript
from src.infrastructure.speech.audio_processor import AudioProcessor

logger = structlog.get_logger(__name__)


class TranscribeAudioUseCase:
    """Validate uploaded audio, then transcribe it.

    Validation order is intentional — cheapest checks first, so garbage is
    rejected before paying for ffprobe/ffmpeg/Groq:

      1. Empty  → 400   (no work)
      2. Too big → 413  (no work)
      3. ffprobe → 400  (cheap)
      4. Duration bounds → 400/413
      5. Silence check  → 422
      6. Transcribe     → 503 on failure
    """

    def __init__(self, stt: SpeechToText, audio_processor: AudioProcessor) -> None:
        self.stt = stt
        self.audio_processor = audio_processor

    async def execute(self, audio_bytes: bytes, filename: str, content_type: str) -> Transcript:
        if not audio_bytes:
            raise AudioError("EMPTY", "Uploaded audio is empty", status_code=400)

        if len(audio_bytes) > settings.STT_MAX_AUDIO_BYTES:
            mb = len(audio_bytes) // (1024 * 1024)
            max_mb = settings.STT_MAX_AUDIO_BYTES // (1024 * 1024)
            raise AudioError(
                "TOO_LARGE",
                f"Audio too large ({mb} MB). Max: {max_mb} MB.",
                status_code=413,
            )

        info = await self.audio_processor.probe(audio_bytes)

        if info.duration_s < settings.STT_MIN_DURATION_S:
            raise AudioError(
                "TOO_SHORT",
                f"Audio too short ({info.duration_s:.2f}s). Min: {settings.STT_MIN_DURATION_S}s.",
                status_code=400,
            )

        if info.duration_s > settings.STT_MAX_DURATION_S:
            raise AudioError(
                "TOO_LONG",
                f"Audio too long ({info.duration_s:.1f}s). "
                f"Max: {settings.STT_MAX_DURATION_S:.0f}s.",
                status_code=413,
            )

        if (
            info.mean_volume_db is not None
            and info.mean_volume_db < settings.STT_SILENCE_THRESHOLD_DB
        ):
            raise AudioError(
                "NO_SPEECH",
                "No speech detected (audio is silent or too quiet).",
                status_code=422,
            )

        transcript = await self.stt.transcribe(audio_bytes, filename, content_type)
        logger.info(
            f"Transcribed {info.duration_s:.1f}s audio via {transcript.engine} "
            f"(lang={transcript.language})"
        )
        return transcript
