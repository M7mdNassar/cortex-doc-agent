from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from src.api.dependencies.providers import get_ask_question_uc
from src.api.schemas.chat import ChatRequest
from src.application.use_cases.ask_question import AskQuestionUseCase

router = APIRouter()


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    uc: Annotated[AskQuestionUseCase, Depends(get_ask_question_uc)],
) -> StreamingResponse:
    return StreamingResponse(
        uc.execute_stream(request.message, request.conversation_id),
        media_type="text/event-stream",
    )
