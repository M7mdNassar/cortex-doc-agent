import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities.conversation import Conversation, Message
from src.domain.ports.conversation_repository import (
    ConversationRepository as IConversationRepository,
)
from src.infrastructure.relational.models import (
    ConversationModel,
    MessageModel,
)

logger = structlog.get_logger(__name__)


class ConversationRepository(IConversationRepository):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def save(self, conversation: Conversation) -> None:
        """Append-only save.

        Loads the existing message count and inserts only the tail of
        ``conversation.messages``. This makes ``_save_turn`` (one user + one
        assistant message) cost exactly two INSERTs regardless of history
        length — previous behavior deleted and re-inserted every message on
        every turn (M4).
        """
        existing = await self.session.get(ConversationModel, conversation.id)
        if not existing:
            self.session.add(
                ConversationModel(
                    id=conversation.id,
                    user_id=conversation.user_id,
                )
            )
            await self.session.flush()  # ensure parent exists before children
            existing_count = 0
        else:
            count_stmt = (
                select(func.count())
                .select_from(MessageModel)
                .where(MessageModel.conversation_id == conversation.id)
            )
            count_result = await self.session.execute(count_stmt)
            existing_count = count_result.scalar() or 0

        new_messages = conversation.messages[existing_count:]
        if not new_messages:
            # No-op: caller saved the same state twice. Log at debug for
            # visibility without spamming production logs.
            logger.debug(
                f"No new messages for conversation {conversation.id} "
                f"(existing={existing_count}, domain={len(conversation.messages)})"
            )
            await self.session.commit()
            return

        for msg in new_messages:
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
            # Bulk delete messages first (matches M3 pattern — the FK has no
            # DB-level cascade, so ORM cascade is O(n) and would issue one
            # DELETE per message).
            await self.session.execute(
                delete(MessageModel).where(MessageModel.conversation_id == conversation_id)
            )
            await self.session.delete(model)
            await self.session.commit()
