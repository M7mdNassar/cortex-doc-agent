"use client";

import { useEffect, useRef, useState } from "react";
import { useChat } from "@/hooks/useChat";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { InputBar } from "@/components/chat/InputBar";
import { AgentPipeline } from "@/components/chat/AgentPipeline";
import { EvidencePanel } from "@/components/chat/EvidencePanel";
import { Citation } from "@/lib/api";
import { AlertCircle, Sparkles, Plus, Search, Brain } from "lucide-react";
import { useChatHistory } from "@/providers/ChatProvider";

export default function ChatPage() {
  const { messages, sendMessage, isLoading, stage, error, feedbackMessage } = useChat();
  const { activeId, createNewChat } = useChatHistory();
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading, stage, feedbackMessage]);

  return (
    <div className="flex flex-col h-full relative">
      <div className="flex-1 overflow-y-auto p-4 sm:p-8">
        {/* Matches the 110px input bar height + 20px gap */}
        <div className="max-w-4xl mx-auto pb-[130px]">

          {!activeId || messages.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-[70vh] text-center animate-fade-in-up">
              <div className="w-24 h-24 bg-teal-500/10 rounded-3xl flex items-center justify-center mb-8 shadow-[0_0_30px_rgba(20,184,166,0.1)] border border-teal-500/20">
                <Sparkles className="w-12 h-12 text-teal-400" />
              </div>
              <h2 className="text-4xl font-bold text-white mb-4 tracking-tight">
                Chat with your Knowledge Base
              </h2>
              <p className="text-slate-400 max-w-lg text-lg leading-relaxed mb-8">
                Our 3-Agent team will retrieve evidence, analyze the data, and generate answers backed by precise citations.
              </p>
              <button
                onClick={createNewChat}
                className="flex items-center gap-2 px-6 py-3 bg-teal-600/20 text-teal-300 border border-teal-500/30 rounded-xl hover:bg-teal-600/30 hover:text-teal-200 transition-all font-medium shadow-[0_0_15px_rgba(20,184,166,0.1)]"
              >
                <Plus className="w-5 h-5" /> Start a New Conversation
              </button>
            </div>
          ) : (
            <>
              {messages.map((msg) => (
                <MessageBubble
                  key={msg.id}
                  message={msg}
                  onCitationClick={setActiveCitation}
                  activeCitation={activeCitation}
                />
              ))}

              {isLoading && (
                <div className="flex flex-col items-center justify-center mb-8 animate-fade-in-up mt-8">
                  <AgentPipeline stage={stage} />

                  <div className="mt-4 min-h-[40px] flex items-center justify-center">
                    {feedbackMessage ? (
                      <div className="flex items-center gap-3 px-5 py-2.5 bg-slate-800/40 border border-slate-700/50 rounded-full max-w-2xl text-sm text-slate-300 shadow-lg backdrop-blur-sm">
                        <Search className="w-4 h-4 text-teal-400 animate-pulse" />
                        <span className="italic">{feedbackMessage}</span>
                      </div>
                    ) : stage === "analyzing" ? (
                      <div className="flex items-center gap-3 px-5 py-2.5 bg-slate-800/40 border border-slate-700/50 rounded-full max-w-2xl text-sm text-slate-300 shadow-lg backdrop-blur-sm">
                        <Brain className="w-4 h-4 text-teal-400 animate-pulse" />
                        <span className="italic">Analyst is evaluating the evidence...</span>
                      </div>
                    ) : null}
                  </div>
                </div>
              )}
            </>
          )}

          {error && (
            <div className="flex justify-center mb-8 animate-fade-in-up">
              <div className="flex items-center gap-3 px-6 py-4 bg-red-500/10 text-red-400 rounded-2xl border border-red-500/20 text-sm shadow-sm font-medium">
                <AlertCircle className="w-5 h-5" /> {error}
              </div>
            </div>
          )}

          <div ref={scrollRef} className="h-4" />
        </div>
      </div>

      <InputBar onSend={sendMessage} isLoading={isLoading} />
      <EvidencePanel citation={activeCitation} onClose={() => setActiveCitation(null)} />
    </div>
  );
}