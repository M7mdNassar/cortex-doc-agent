from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities.conversation import Conversation, Message
from src.domain.ports.conversation_repository import (
    ConversationRepository as IConversationRepository,
)
from src.infrastructure.relational.models import (
    ConversationModel,
    MessageModel,
)


class ConversationRepository(IConversationRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def save(self, conversation: Conversation) -> None:
        existing = await self.session.get(ConversationModel, conversation.id)
        if not existing:
            self.session.add(
                ConversationModel(
                    id=conversation.id,
                    user_id=conversation.user_id,
                )
            )

        # Replace-all is simple and idempotent for small conversations.
        await self.session.execute(
            delete(MessageModel).where(MessageModel.conversation_id == conversation.id)
        )
        for msg in conversation.messages:
            self.session.add(
                MessageModel(
                    conversation_id=conversation.id,
                    role=msg.role,
                    content=msg.content,
                    created_at=msg.timestamp,
                )
            )

        await self.session.commit()

    async def get(self, conversation_id: str) -> Conversation | None:
        header = await self.session.get(ConversationModel, conversation_id)
        if not header:
            return None

        msgs_result = await self.session.execute(
            select(MessageModel)
            .where(MessageModel.conversation_id == conversation_id)
            .order_by(MessageModel.created_at)
        )
        messages = [
            Message(role=m.role, content=m.content, timestamp=m.created_at)
            for m in msgs_result.scalars().all()
        ]
        return Conversation(
            id=header.id,
            user_id=header.user_id,
            messages=messages,
        )

    async def delete(self, conversation_id: str) -> None:
        model = await self.session.get(ConversationModel, conversation_id)
        if model:
            # Cascade removes child messages (relationship cascade configured
            # on ConversationModel).
            await self.session.delete(model)
            await self.session.commit()
