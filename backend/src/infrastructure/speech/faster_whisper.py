import asyncio
import contextlib
import tempfile
from pathlib import Path
from typing import Any, ClassVar, Self

import structlog

from src.core.config import settings
from src.core.errors import AudioError
from src.domain.ports.speech_to_text import SpeechToText
from src.domain.value_objects.transcript import Transcript

from .audio_processor import AudioProcessor

logger = structlog.get_logger(__name__)


class _ModelLoader:
    """Process-wide singleton — loads the ONNX/CTranslate2 model once.

    faster-whisper uses CTranslate2 (no PyTorch) so the install adds ~200 MB
    instead of ~2 GB. The model itself (~74 MB for base.en) is downloaded to
    ``~/.cache/huggingface`` on first use. In Docker, that cache is inside the
    existing ``model_cache`` volume mount, so it survives restarts.
    """

    _instance: ClassVar[Self | None] = None
    _model: Any = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            logger.info(f"Loading faster-whisper model: {settings.FASTER_WHISPER_MODEL}")
            self._model = WhisperModel(
                settings.FASTER_WHISPER_MODEL,
                device="cpu",
                compute_type="int8",
            )
            logger.info("faster-whisper model loaded")
        return self._model


_loader = _ModelLoader()


class FasterWhisperAdapter(SpeechToText):
    """Local fallback STT — CPU-only, no network, no API key.

    Triggered only when Groq is down. Converts to 16 kHz mono WAV first
    (faster-whisper can't read webm/opus directly).
    """

    def __init__(self, audio_processor: AudioProcessor | None = None) -> None:
        self.audio_processor = audio_processor or AudioProcessor()

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
    ) -> Transcript:
        try:
            model = _loader.load()
        except Exception as e:
            raise AudioError(
                "TRANSCRIPTION_FAILED",
                f"faster-whisper unavailable: {e}",
                status_code=503,
            ) from e

        wav_bytes = await self.audio_processor.to_wav16k_mono(audio_bytes)

        def _run() -> tuple[str, str | None, float, float | None]:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(wav_bytes)
                tmp = Path(f.name)
            try:
                segments, info = model.transcribe(str(tmp), vad_filter=True, language=None)
                text = " ".join(s.text.strip() for s in segments).strip()
                lang = getattr(info, "language", None)
                dur = float(getattr(info, "duration", 0.0) or 0.0)
                prob = float(getattr(info, "language_probability", 0.0) or 0.0)
                return text, lang, dur, (prob or None)
            finally:
                with contextlib.suppress(OSError):
                    tmp.unlink()

        text, lang, dur, conf = await asyncio.to_thread(_run)
        if not text:
            raise AudioError("NO_SPEECH", "faster-whisper returned empty transcript")

        return Transcript(
            text=text,
            language=lang,
            duration_s=dur,
            engine=f"faster-whisper:{settings.FASTER_WHISPER_MODEL}",
            confidence=conf,
        )
