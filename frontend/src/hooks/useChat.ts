import { useState } from "react";
import { api, Citation } from "@/lib/api";
import { useChatHistory } from "@/providers/ChatProvider";

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  tools_used?: string[];
};

export type AgentStage = "idle" | "retrieving" | "analyzing" | "answering";

export function useChat() {
  const {
    conversations,
    activeId,
    createNewChat,
    updateActiveChat,
    updateConversationId,
  } = useChatHistory();

  const [isLoading, setIsLoading] = useState(false);
  const [stage, setStage] = useState<AgentStage>("idle");
  const [error, setError] = useState<string | null>(null);
  const [feedbackMessage, setFeedbackMessage] = useState<string | null>(null);

  const activeChat = conversations.find((c) => c.id === activeId);
  const messages = activeChat?.messages || [];

  const sendMessage = async (content: string) => {
    if (!content.trim() || isLoading) return;

    // ── 1. Resolve chat id up front (fixes first-message-in-new-chat) ──
    // We capture the concrete chat id so that the subsequent
    // updateActiveChat calls target the right conversation even if
    // `activeId` in this closure is still null.
    let chatId = activeId;
    if (!chatId) {
      chatId = createNewChat();
    }

    const currentChat = conversations.find((c) => c.id === chatId);
    const currentMessages = currentChat?.messages || [];
    const backendConvId = currentChat?.conversation_id;

    // ── 2. Append the user message ───────────────────────────────────
    const userMsg: Message = {
      id: Date.now().toString(),
      role: "user",
      content,
    };
    const newMessages = [...currentMessages, userMsg];
    updateActiveChat(newMessages, undefined, chatId);

    // ── 3. Start streaming ───────────────────────────────────────────
    setIsLoading(true);
    setError(null);
    setStage("retrieving");
    setFeedbackMessage(null);

    try {
      const stream = api.chatStream(content, backendConvId);
      let fullContent = "";
      let citations: Citation[] = [];
      let toolsUsed: string[] = [];
      const assistantMsgId = (Date.now() + 1).toString();

      const updateAssistant = (text: string) => {
        updateActiveChat(
          [
            ...newMessages,
            {
              id: assistantMsgId,
              role: "assistant",
              content: text,
              citations,
              tools_used: toolsUsed,
            },
          ],
          undefined,
          chatId
        );
      };

      for await (const chunk of stream) {
        switch (chunk.event) {
          case "state":
            setStage(chunk.data.state as AgentStage);
            break;

          case "feedback":
            setFeedbackMessage(chunk.data.message);
            break;

          case "token":
            setFeedbackMessage(null);
            fullContent += chunk.data.token;
            updateAssistant(fullContent);
            break;

          case "correction":
            // Backend stripped hallucinated citations — replace text.
            fullContent = chunk.data.answer;
            updateAssistant(fullContent);
            break;

          case "metadata":
            citations = chunk.data.citations ?? [];
            toolsUsed = chunk.data.tools_used ?? [];

            // Persist the backend conversation ID once so future turns
            // can reference this conversation server-side.
            if (chunk.data.conversation_id && !backendConvId) {
              updateConversationId(chatId, chunk.data.conversation_id);
            }

            updateAssistant(fullContent);
            break;

          case "error":
            // Backend told us the pipeline crashed. Surface it and stop
            // trying to accumulate tokens — the stream is done.
            setError(chunk.data.message || "The agents could not complete the request.");
            break;
        }
      }
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Failed to get a response."
      );
    } finally {
      setIsLoading(false);
      setStage("idle");
      setFeedbackMessage(null);
    }
  };

  return { messages, sendMessage, isLoading, stage, error, feedbackMessage };
}