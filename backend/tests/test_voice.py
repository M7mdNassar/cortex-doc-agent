from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.use_cases.transcribe_audio import TranscribeAudioUseCase
from src.core.errors import AudioError
from src.domain.value_objects.transcript import Transcript
from src.infrastructure.speech.audio_processor import AudioInfo
from src.infrastructure.speech.router import SpeechRouter


def _processor(info: AudioInfo) -> MagicMock:
    proc = MagicMock()
    proc.probe = AsyncMock(return_value=info)
    return proc


def _ok_info(duration_s: float = 2.0, mean_db: float = -20.0) -> AudioInfo:
    return AudioInfo(
        duration_s=duration_s,
        codec="opus",
        container="webm",
        mean_volume_db=mean_db,
        max_volume_db=-3.0,
    )


@pytest.mark.asyncio
async def test_happy_path_returns_transcript():
    stt = AsyncMock()
    stt.transcribe.return_value = Transcript(
        text="hello world",
        language="en",
        duration_s=2.0,
        engine="groq:whisper-large-v3",
    )
    uc = TranscribeAudioUseCase(stt=stt, audio_processor=_processor(_ok_info()))

    result = await uc.execute(b"fake-webm", "x.webm", "audio/webm")

    assert result.text == "hello world"
    assert result.engine.startswith("groq:")
    stt.transcribe.assert_awaited_once()


@pytest.mark.asyncio
async def test_empty_audio_rejected():
    stt = AsyncMock()
    uc = TranscribeAudioUseCase(stt=stt, audio_processor=_processor(_ok_info()))

    with pytest.raises(AudioError) as exc:
        await uc.execute(b"", "x.webm", "audio/webm")
    assert exc.value.code == "AUDIO_EMPTY"
    assert exc.value.status_code == 400
    stt.transcribe.assert_not_awaited()


@pytest.mark.asyncio
async def test_too_large_rejected(monkeypatch):
    monkeypatch.setattr(
        "src.application.use_cases.transcribe_audio.settings.STT_MAX_AUDIO_BYTES",
        10,
    )
    stt = AsyncMock()
    uc = TranscribeAudioUseCase(stt=stt, audio_processor=_processor(_ok_info()))

    with pytest.raises(AudioError) as exc:
        await uc.execute(b"x" * 20, "x.webm", "audio/webm")
    assert exc.value.code == "AUDIO_TOO_LARGE"
    assert exc.value.status_code == 413
    stt.transcribe.assert_not_awaited()


@pytest.mark.asyncio
async def test_too_short_rejected():
    stt = AsyncMock()
    uc = TranscribeAudioUseCase(stt=stt, audio_processor=_processor(_ok_info(duration_s=0.2)))

    with pytest.raises(AudioError) as exc:
        await uc.execute(b"x", "x.webm", "audio/webm")
    assert exc.value.code == "AUDIO_TOO_SHORT"


@pytest.mark.asyncio
async def test_too_long_rejected():
    stt = AsyncMock()
    uc = TranscribeAudioUseCase(stt=stt, audio_processor=_processor(_ok_info(duration_s=400)))

    with pytest.raises(AudioError) as exc:
        await uc.execute(b"x", "x.webm", "audio/webm")
    assert exc.value.code == "AUDIO_TOO_LONG"


@pytest.mark.asyncio
async def test_silent_audio_rejected():
    stt = AsyncMock()
    uc = TranscribeAudioUseCase(stt=stt, audio_processor=_processor(_ok_info(mean_db=-70.0)))

    with pytest.raises(AudioError) as exc:
        await uc.execute(b"x", "x.webm", "audio/webm")
    assert exc.value.code == "AUDIO_NO_SPEECH"
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_router_falls_back_on_primary_failure():
    primary = AsyncMock()
    primary.transcribe.side_effect = AudioError(
        "TRANSCRIPTION_FAILED", "groq down", status_code=503
    )
    fallback = AsyncMock()
    fallback.transcribe.return_value = Transcript(
        text="fallback text",
        language="en",
        duration_s=2.0,
        engine="faster-whisper:base.en",
    )

    router = SpeechRouter(primary=primary, fallback=fallback)
    result = await router.transcribe(b"x", "x.webm", "audio/webm")

    assert result.text == "fallback text"
    assert "faster-whisper" in result.engine
    fallback.transcribe.assert_awaited_once()


@pytest.mark.asyncio
async def test_router_does_not_retry_on_no_speech():
    primary = AsyncMock()
    primary.transcribe.side_effect = AudioError("NO_SPEECH", "silent")
    fallback = AsyncMock()

    router = SpeechRouter(primary=primary, fallback=fallback)

    with pytest.raises(AudioError) as exc:
        await router.transcribe(b"x", "x.webm", "audio/webm")
    assert exc.value.code == "AUDIO_NO_SPEECH"
    fallback.transcribe.assert_not_awaited()


@pytest.mark.asyncio
async def test_router_returns_503_when_both_fail():
    primary = AsyncMock()
    primary.transcribe.side_effect = RuntimeError("boom")
    fallback = AsyncMock()
    fallback.transcribe.side_effect = RuntimeError("boom too")

    router = SpeechRouter(primary=primary, fallback=fallback)

    with pytest.raises(AudioError) as exc:
        await router.transcribe(b"x", "x.webm", "audio/webm")
    assert exc.value.code == "AUDIO_TRANSCRIPTION_FAILED"
    assert exc.value.status_code == 503
