"use client";

import {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
  ReactNode,
} from "react";
import { Message } from "@/hooks/useChat";
import { api } from "@/lib/api";

export type Conversation = {
  id: string;
  /** Backend-assigned conversation ID. null until the first message completes. */
  conversation_id?: string;
  title: string;
  messages: Message[];
  updatedAt: number;
};

type ChatContextType = {
  conversations: Conversation[];
  activeId: string | null;
  setActiveId: (id: string) => void;
  createNewChat: () => string;
  updateActiveChat: (messages: Message[], title?: string, chatId?: string) => void;
  updateConversationId: (chatId: string, backendId: string) => void;
  deleteChat: (id: string) => void;
};

const ChatContext = createContext<ChatContextType | null>(null);

const STORAGE_KEY_HISTORY = "nlp_doc_chat_history";
const STORAGE_KEY_ACTIVE = "nlp_doc_chat_active_id";

export function ChatProvider({ children }: { children: ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    const savedHistory = localStorage.getItem(STORAGE_KEY_HISTORY);
    const savedActive = localStorage.getItem(STORAGE_KEY_ACTIVE);

    if (savedHistory) {
      try {
        const parsed: Conversation[] = JSON.parse(savedHistory);
        setConversations(parsed);

        const stillExists = savedActive && parsed.some((c) => c.id === savedActive);
        if (stillExists) {
          setActiveId(savedActive);
        } else if (parsed.length > 0) {
          const mostRecent = [...parsed].sort((a, b) => b.updatedAt - a.updatedAt)[0];
          setActiveId(mostRecent.id);
        }
      } catch (e) {
        console.error("Failed to parse chat history", e);
      }
    }
    setHydrated(true);
  }, []);

  useEffect(() => {
    if (!hydrated) return;
    if (conversations.length > 0) {
      localStorage.setItem(STORAGE_KEY_HISTORY, JSON.stringify(conversations));
    } else {
      localStorage.removeItem(STORAGE_KEY_HISTORY);
    }
  }, [conversations, hydrated]);

  useEffect(() => {
    if (!hydrated) return;
    if (activeId) {
      localStorage.setItem(STORAGE_KEY_ACTIVE, activeId);
    } else {
      localStorage.removeItem(STORAGE_KEY_ACTIVE);
    }
  }, [activeId, hydrated]);

  // Keep activeId valid if the active chat disappears (e.g. after delete).
  useEffect(() => {
    if (!activeId) return;
    if (!conversations.some((c) => c.id === activeId)) {
      setActiveId(conversations[0]?.id ?? null);
    }
  }, [conversations, activeId]);

  const createNewChat = useCallback((): string => {
    const newChat: Conversation = {
      id: Date.now().toString(),
      conversation_id: undefined,
      title: "New Conversation",
      messages: [],
      updatedAt: Date.now(),
    };
    setConversations((prev) => [newChat, ...prev]);
    setActiveId(newChat.id);
    return newChat.id;
  }, []);

  const updateActiveChat = useCallback(
    (messages: Message[], title?: string, chatId?: string) => {
      const targetId = chatId ?? activeId;
      if (!targetId) return;

      setConversations((prev) =>
        prev.map((c) => {
          if (c.id !== targetId) return c;

          let newTitle = c.title;
          if (newTitle === "New Conversation" && messages.length > 0) {
            const firstUser = messages.find((m) => m.role === "user");
            if (firstUser) {
              newTitle =
                firstUser.content.slice(0, 30) +
                (firstUser.content.length > 30 ? "..." : "");
            }
          }

          return {
            ...c,
            messages,
            title: title || newTitle,
            updatedAt: Date.now(),
          };
        })
      );
    },
    [activeId]
  );

  const updateConversationId = useCallback(
    (chatId: string, backendId: string) => {
      setConversations((prev) =>
        prev.map((c) =>
          c.id === chatId ? { ...c, conversation_id: backendId } : c
        )
      );
    },
    []
  );

  const deleteChat = useCallback(
    (id: string) => {
      // Capture before removing from local state so we know whether the
      // backend conversation exists at all (chats deleted before the first
      // turn completes have no server-side row).
      const chat = conversations.find((c) => c.id === id);

      setConversations((prev) => prev.filter((c) => c.id !== id));

      if (chat?.conversation_id) {
        // Fire-and-forget: orphaned server rows are a minor leak; failing
        // the UI deletion because the backend is offline is worse.
        api.deleteConversation(chat.conversation_id).catch((err) => {
          console.warn("Failed to delete conversation on server:", err);
        });
      }
    },
    [conversations]
  );

  return (
    <ChatContext.Provider
      value={{
        conversations,
        activeId,
        setActiveId,
        createNewChat,
        updateActiveChat,
        updateConversationId,
        deleteChat,
      }}
    >
      {children}
    </ChatContext.Provider>
  );
}

export function useChatHistory() {
  const context = useContext(ChatContext);
  if (!context) {
    throw new Error("useChatHistory must be used within ChatProvider");
  }
  return context;
}