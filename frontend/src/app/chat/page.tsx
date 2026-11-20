"use client";

import { useEffect, useRef, useState } from "react";
import { Sparkles } from "lucide-react";
import { useChat } from "@/hooks/useChat";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { InputBar } from "@/components/chat/InputBar";
import { AgentPipeline } from "@/components/chat/AgentPipeline";
import { EvidencePanel } from "@/components/chat/EvidencePanel";
import { Citation } from "@/lib/api";

const SUGGESTIONS = [
  "What are the main findings in my documents?",
  "Compare the methodologies across the papers",
  "Calculate the average accuracy",
  "Summarize the most important points",
];

export default function ChatPage() {
  const {
    messages,
    sendMessage,
    transcribeAudio,
    isLoading,
    stage,
    error,
    feedbackMessage,
    ttsEnabled,
    setTtsEnabled,
  } = useChat();

  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [messages, isLoading]);

  return (
    <div className="flex-1 flex flex-col min-h-0 relative">
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 pt-8 pb-40">
        <div className="max-w-4xl mx-auto">
          {messages.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-20 text-center">
              <div className="flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-teal-400 to-teal-600 shadow-[0_0_25px_rgba(20,184,166,0.5)] mb-6">
                <Sparkles className="h-8 w-8 text-white" />
              </div>
              <h1 className="text-3xl font-bold text-white mb-2">
                Ask your documents
              </h1>
              <p className="text-slate-400 mb-8 max-w-md">
                Upload documents in the Knowledge Base, then ask anything about
                them. You can type, or click the microphone to record.
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 max-w-2xl w-full">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    onClick={() => sendMessage(s)}
                    className="p-4 bg-white/5 border border-white/10 rounded-xl text-sm text-slate-300 text-left hover:bg-white/10 hover:border-teal-500/30 transition-all"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <>
              <AgentPipeline stage={stage} />
              {messages.map((msg) => (
                <MessageBubble
                  key={msg.id}
                  message={msg}
                  activeCitation={activeCitation}
                  onCitationClick={setActiveCitation}
                />
              ))}
            </>
          )}

          {feedbackMessage && (
            <div className="text-sm text-slate-500 italic text-center mb-4">
              {feedbackMessage}
            </div>
          )}

          {error && (
            <div className="p-4 bg-red-500/10 border border-red-500/20 rounded-xl mb-4">
              <p className="text-sm text-red-300">{error}</p>
            </div>
          )}
        </div>
      </div>

      <InputBar
        onSend={sendMessage}
        isLoading={isLoading}
        onVoiceTranscript={transcribeAudio}
        ttsEnabled={ttsEnabled}
        onToggleTts={() => setTtsEnabled(!ttsEnabled)}
      />

      <EvidencePanel
        citation={activeCitation}
        onClose={() => setActiveCitation(null)}
      />
    </div>
  );
}