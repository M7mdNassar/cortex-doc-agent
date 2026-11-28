from src.domain.ports.conversation_repository import ConversationRepository


class DeleteConversationUseCase:
    """Idempotent — deleting a missing conversation is a no-op."""

    def __init__(self, conv_repo: ConversationRepository):
        self.conv_repo = conv_repo

    async def execute(self, conversation_id: str) -> None:
        await self.conv_repo.delete(conversation_id)
