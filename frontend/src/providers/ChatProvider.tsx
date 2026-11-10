"use client";

import { createContext, useContext, useState, useEffect, ReactNode } from "react";
import { Message } from "@/hooks/useChat";

export type Conversation = {
  id: string;
  title: string;
  messages: Message[];
  updatedAt: number;
};

type ChatContextType = {
  conversations: Conversation[];
  activeId: string | null;
  setActiveId: (id: string) => void;
  createNewChat: () => void;
  updateActiveChat: (messages: Message[], title?: string) => void;
  deleteChat: (id: string) => void;
};

const ChatContext = createContext<ChatContextType | null>(null);

export function ChatProvider({ children }: { children: ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);

  // Load from local storage on mount
  useEffect(() => {
    const saved = localStorage.getItem("nlp_doc_chat_history");
    if (saved) {
      try {
        const parsed = JSON.parse(saved);
        setConversations(parsed);
        if (parsed.length > 0) setActiveId(parsed[0].id);
      } catch (e) {
        console.error("Failed to parse chat history", e);
      }
    }
  }, []);

  // Save to local storage whenever conversations change
  useEffect(() => {
    if (conversations.length > 0) {
      localStorage.setItem("nlp_doc_chat_history", JSON.stringify(conversations));
    } else {
      localStorage.removeItem("nlp_doc_chat_history");
    }
  }, [conversations]);

  const createNewChat = () => {
    const newChat: Conversation = {
      id: Date.now().toString(),
      title: "New Conversation",
      messages: [],
      updatedAt: Date.now(),
    };
    setConversations((prev) => [newChat, ...prev]);
    setActiveId(newChat.id);
  };

  const updateActiveChat = (messages: Message[], title?: string) => {
    if (!activeId) return;

    setConversations((prev) =>
      prev.map((c) => {
        if (c.id === activeId) {
          let newTitle = c.title;
          // Auto-generate title based on first user message
          if (newTitle === "New Conversation" && messages.length > 0) {
            newTitle = messages[0].content.slice(0, 30) + (messages[0].content.length > 30 ? "..." : "");
          }
          return { ...c, messages, title: title || newTitle, updatedAt: Date.now() };
        }
        return c;
      })
    );
  };

  const deleteChat = (id: string) => {
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeId === id) {
      setActiveId(conversations.length > 1 ? conversations.find((c) => c.id !== id)?.id || null : null);
    }
  };

  return (
    <ChatContext.Provider value={{ conversations, activeId, setActiveId, createNewChat, updateActiveChat, deleteChat }}>
      {children}
    </ChatContext.Provider>
  );
}

export function useChatHistory() {
  const context = useContext(ChatContext);
  if (!context) throw new Error("useChatHistory must be used within ChatProvider");
  return context;
}