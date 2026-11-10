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

  const activeChat = conversations.find((c) => c.id === activeId);
  const messages = activeChat?.messages || [];

  const sendMessage = async (content: string) => {
    if (!content.trim() || isLoading) return;
    if (!activeId) createNewChat();

    const userMsg: Message = { id: Date.now().toString(), role: "user", content };
    const newMessages = [...messages, userMsg];
    updateActiveChat(newMessages);

    // Create a placeholder for the streaming assistant message
    const assistantMsgId = (Date.now() + 1).toString();
    const assistantMsg: Message = {
      id: assistantMsgId,
      role: "assistant",
      content: "", // Start empty
    };
    updateActiveChat([...newMessages, assistantMsg]);

    setIsLoading(true);
    setError(null);
    setStage("retrieving");

    try {
      const stream = api.chatStream(content);
      let fullContent = "";
      let citations: Citation[] = [];
      let toolsUsed: string[] = [];

      for await (const chunk of stream) {
        if (chunk.event === "state") {
          setStage(chunk.data.state);
        } else if (chunk.event === "token") {
          fullContent += chunk.data.token;
          // Update the specific message in the conversation
          updateActiveChat([
            ...newMessages,
            { ...assistantMsg, content: fullContent }
          ]);
        } else if (chunk.event === "metadata") {
          citations = chunk.data.citations;
          toolsUsed = chunk.data.tools_used;
          // Final update with citations and tools
          updateActiveChat([
            ...newMessages,
            { ...assistantMsg, content: fullContent, citations, tools_used: toolsUsed }
          ]);
        }
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to get a response.");
    } finally {
      setIsLoading(false);
      setStage("idle");
    }
  };

  return { messages, sendMessage, isLoading, stage, error };
}
