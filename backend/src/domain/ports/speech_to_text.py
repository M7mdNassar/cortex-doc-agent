from typing import Protocol

from ..value_objects.transcript import Transcript


class SpeechToText(Protocol):
    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
    ) -> Transcript: ...
