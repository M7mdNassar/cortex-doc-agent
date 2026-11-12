from collections.abc import AsyncGenerator

from src.application.agents.orchestrator.orchestrator import Orchestrator


class AskQuestionUseCase:
    def __init__(self, orchestrator: Orchestrator):
        self.orchestrator = orchestrator

    async def execute_stream(
        self, question: str, conversation_id: str | None = None
    ) -> AsyncGenerator[str, None]:
        async for chunk in self.orchestrator.process_stream(
            question, conversation_id
        ):
            yield chunk
