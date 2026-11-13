from typing import Annotated

from fastapi import APIRouter, Depends

from src.api.dependencies.providers import get_delete_conversation_uc
from src.application.use_cases.delete_conversation import DeleteConversationUseCase

router = APIRouter()


@router.delete("/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    uc: Annotated[DeleteConversationUseCase, Depends(get_delete_conversation_uc)],
) -> dict[str, str]:
    await uc.execute(conversation_id)
    return {"status": "deleted"}
