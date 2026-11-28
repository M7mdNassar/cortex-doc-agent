import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import StreamingResponse

from src.api.dependencies.providers import (
    get_ask_question_uc,
    get_transcribe_audio_uc,
)
from src.application.use_cases.ask_question import AskQuestionUseCase
from src.application.use_cases.transcribe_audio import TranscribeAudioUseCase

router = APIRouter()


@router.post("/transcribe")
async def transcribe(
    audio: Annotated[UploadFile, File()],
    uc: Annotated[TranscribeAudioUseCase, Depends(get_transcribe_audio_uc)],
) -> dict[str, str | float | None]:
    """Audio → transcript. Client can edit the text before sending to chat.

    Errors are real HTTP status codes (400/413/422/503) — not SSE events —
    so the frontend can branch on status without parsing a stream.
    """
    audio_bytes = await audio.read()
    transcript = await uc.execute(
        audio_bytes,
        filename=audio.filename or "audio.webm",
        content_type=audio.content_type or "audio/webm",
    )
    return {
        "text": transcript.text,
        "language": transcript.language,
        "duration_s": transcript.duration_s,
        "engine": transcript.engine,
    }


@router.post("/chat")
async def voice_chat(
    audio: Annotated[UploadFile, File()],
    stt_uc: Annotated[TranscribeAudioUseCase, Depends(get_transcribe_audio_uc)],
    chat_uc: Annotated[AskQuestionUseCase, Depends(get_ask_question_uc)],
    conversation_id: Annotated[str | None, Form()] = None,
) -> StreamingResponse:
    """One-shot voice → answer, streamed over SSE.

    Transcribes FIRST (synchronously), so validation failures surface as
    normal HTTP errors before a stream starts. Then emits an initial
    ``transcript`` event followed by the normal chat stream.
    """
    audio_bytes = await audio.read()
    transcript = await stt_uc.execute(
        audio_bytes,
        filename=audio.filename or "audio.webm",
        content_type=audio.content_type or "audio/webm",
    )

    async def event_stream():
        yield (
            "event: transcript\n"
            f"data: {
                json.dumps(
                    {
                        'text': transcript.text,
                        'language': transcript.language,
                        'duration_s': transcript.duration_s,
                        'engine': transcript.engine,
                    }
                )
            }\n\n"
        )
        async for chunk in chat_uc.execute_stream(transcript.text, conversation_id):
            yield chunk

    return StreamingResponse(event_stream(), media_type="text/event-stream")
