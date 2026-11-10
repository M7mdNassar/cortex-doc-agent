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
  const { conversations, activeId, createNewChat, updateActiveChat } = useChatHistory();
  const [isLoading, setIsLoading] = useState(false);
  const [stage, setStage] = useState<AgentStage>("idle");
  const [error, setError] = useState<string | null>(null);
  const [feedbackMessage, setFeedbackMessage] = useState<string | null>(null);

  const activeChat = conversations.find((c) => c.id === activeId);
  const messages = activeChat?.messages || [];

  const sendMessage = async (content: string) => {
    if (!content.trim() || isLoading) return;
    if (!activeId) createNewChat();

    const userMsg: Message = { id: Date.now().toString(), role: "user", content };
    const newMessages = [...messages, userMsg];
    updateActiveChat(newMessages); // Only add the user message initially

    setIsLoading(true);
    setError(null);
    setStage("retrieving");
    setFeedbackMessage(null);

    try {
      const stream = api.chatStream(content);
      let fullContent = "";
      let citations: Citation[] = [];
      let toolsUsed: string[] = [];
      let hasAddedAssistantMsg = false;
      const assistantMsgId = (Date.now() + 1).toString();

      for await (const chunk of stream) {
        if (chunk.event === "state") {
          setStage(chunk.data.state);
        } else if (chunk.event === "feedback") {
          setFeedbackMessage(chunk.data.message);
        } else if (chunk.event === "token") {
          setFeedbackMessage(null);
          fullContent += chunk.data.token;

          if (!hasAddedAssistantMsg) {
            hasAddedAssistantMsg = true;
            updateActiveChat([
              ...newMessages,
              { id: assistantMsgId, role: "assistant", content: fullContent },
            ]);
          } else {
            // Update it on subsequent tokens
            updateActiveChat([
              ...newMessages,
              { id: assistantMsgId, role: "assistant", content: fullContent },
            ]);
          }
        } else if (chunk.event === "metadata") {
          citations = chunk.data.citations;
          toolsUsed = chunk.data.tools_used;

          // Final update with citations and tools
          updateActiveChat([
            ...newMessages,
            { id: assistantMsgId, role: "assistant", content: fullContent, citations, tools_used: toolsUsed },
          ]);
        }
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to get a response.");
    } finally {
      setIsLoading(false);
      setStage("idle");
      setFeedbackMessage(null);
    }
  };

  return { messages, sendMessage, isLoading, stage, error, feedbackMessage };
}