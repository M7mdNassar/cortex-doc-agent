"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, Citation, SSEEvent } from "@/lib/api";
import { useChatHistory } from "@/providers/ChatProvider";

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  tools_used?: string[];
};

export type AgentStage = "idle" | "retrieving" | "analyzing" | "answering";

const TTS_STORAGE_KEY = "cortex_tts_enabled";

function readTtsPreference(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return localStorage.getItem(TTS_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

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
  const [ttsEnabled, setTtsEnabledState] = useState<boolean>(readTtsPreference);
  const ttsRef = useRef(ttsEnabled);

  useEffect(() => {
    ttsRef.current = ttsEnabled;
  }, [ttsEnabled]);

  const setTtsEnabled = useCallback((enabled: boolean) => {
    setTtsEnabledState(enabled);
    if (typeof window !== "undefined") {
      try {
        localStorage.setItem(TTS_STORAGE_KEY, String(enabled));
      } catch {
        /* storage unavailable */
      }
    }
  }, []);

  const activeChat = conversations.find((c) => c.id === activeId);
  const messages = activeChat?.messages || [];

  const speak = useCallback((text: string) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const clean = text
        .replace(/\[\s*[^,\]]+,\s*p\.\s*\d+\s*\]/gi, "")
        .replace(/[#*_`>]/g, "")
        .replace(/\s+/g, " ")
        .trim();
      if (!clean) return;
      const utterance = new SpeechSynthesisUtterance(clean);
      utterance.rate = 1.0;
      utterance.pitch = 1.0;
      window.speechSynthesis.speak(utterance);
    } catch {
      /* TTS is best-effort */
    }
  }, []);

  useEffect(() => {
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const streamIntoAssistant = useCallback(
    async (
      chatId: string,
      baseMessages: Message[],
      stream: AsyncGenerator<SSEEvent, void, unknown>,
      options: { speakAfter?: boolean } = {}
    ) => {
      // Stop any in-flight TTS so it doesn't talk over a new answer.
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }

      let fullContent = "";
      let citations: Citation[] = [];
      let toolsUsed: string[] = [];
      const assistantMsgId = (Date.now() + 1).toString();
      const backendConvId = conversations.find(
        (c) => c.id === chatId
      )?.conversation_id;

      const updateAssistant = (text: string) => {
        updateActiveChat(
          [
            ...baseMessages,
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

      try {
        for await (const chunk of stream) {
          switch (chunk.event) {
            case "transcript":
              break;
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
              fullContent = chunk.data.answer;
              updateAssistant(fullContent);
              break;
            case "metadata":
              citations = chunk.data.citations ?? [];
              toolsUsed = chunk.data.tools_used ?? [];
              if (chunk.data.conversation_id && !backendConvId) {
                updateConversationId(chatId, chunk.data.conversation_id);
              }
              updateAssistant(fullContent);
              break;
            case "error":
              setError(
                chunk.data.message ||
                  "The agents could not complete the request."
              );
              break;
          }
        }

        if (options.speakAfter && ttsRef.current && fullContent) {
          speak(fullContent);
        }
      } finally {
        setIsLoading(false);
        setStage("idle");
        setFeedbackMessage(null);
      }
    },
    [conversations, speak, updateActiveChat, updateConversationId]
  );

  const sendMessage = useCallback(
    async (content: string) => {
      if (!content.trim() || isLoading) return;

      let chatId = activeId;
      if (!chatId) chatId = createNewChat();

      const currentChat = conversations.find((c) => c.id === chatId);
      const currentMessages = currentChat?.messages || [];
      const backendConvId = currentChat?.conversation_id;

      const userMsg: Message = {
        id: Date.now().toString(),
        role: "user",
        content,
      };
      const newMessages = [...currentMessages, userMsg];
      updateActiveChat(newMessages, undefined, chatId);

      setIsLoading(true);
      setError(null);
      setStage("retrieving");
      setFeedbackMessage(null);

      try {
        const stream = api.chatStream(content, backendConvId);
        await streamIntoAssistant(chatId, newMessages, stream, {
          speakAfter: true,
        });
      } catch (err: unknown) {
        setError(
          err instanceof Error ? err.message : "Failed to get a response."
        );
        setIsLoading(false);
        setStage("idle");
      }
    },
    [
      activeId,
      conversations,
      createNewChat,
      isLoading,
      streamIntoAssistant,
      updateActiveChat,
    ]
  );

  /** Transcribe a recorded audio blob. Returns the text or null on failure. */
  const transcribeAudio = useCallback(
    async (audio: Blob): Promise<string | null> => {
      try {
        const result = await api.voiceTranscribe(audio);
        return result.text;
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Could not transcribe audio."
        );
        return null;
      }
    },
    []
  );

  /**
   * Voice-first send: transcribe audio then run the normal chat stream.
   * Used by the "Ask directly" path if you wire it up (default UI uses
   * `transcribeAudio` + normal `sendMessage` for edit-before-send).
   */
  const sendVoiceMessage = useCallback(
    async (audio: Blob) => {
      if (isLoading) return;

      let chatId = activeId;
      if (!chatId) chatId = createNewChat();

      const currentChat = conversations.find((c) => c.id === chatId);
      const currentMessages = currentChat?.messages || [];
      const backendConvId = currentChat?.conversation_id;

      setIsLoading(true);
      setError(null);
      setStage("retrieving");
      setFeedbackMessage(null);

      let transcriptText = "";
      try {
        const transcript = await api.voiceTranscribe(audio);
        transcriptText = transcript.text;
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Could not transcribe audio."
        );
        setIsLoading(false);
        setStage("idle");
        return;
      }

      const userMsg: Message = {
        id: Date.now().toString(),
        role: "user",
        content: transcriptText,
      };
      const newMessages = [...currentMessages, userMsg];
      updateActiveChat(newMessages, undefined, chatId);

      try {
        const stream = api.chatStream(transcriptText, backendConvId);
        await streamIntoAssistant(chatId, newMessages, stream, {
          speakAfter: true,
        });
      } catch (err: unknown) {
        setError(
          err instanceof Error ? err.message : "Failed to get a response."
        );
        setIsLoading(false);
        setStage("idle");
      }
    },
    [
      activeId,
      conversations,
      createNewChat,
      isLoading,
      streamIntoAssistant,
      updateActiveChat,
    ]
  );

  return {
    messages,
    sendMessage,
    sendVoiceMessage,
    transcribeAudio,
    isLoading,
    stage,
    error,
    feedbackMessage,
    ttsEnabled,
    setTtsEnabled,
  };
}