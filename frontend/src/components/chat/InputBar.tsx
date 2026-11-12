"use client";

import { useState, useRef, useEffect } from "react";
import { Send, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";

export function InputBar({ onSend, isLoading }: { onSend: (m: string) => void; isLoading: boolean; }) {
  const [input, setInput] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "inherit";
      textareaRef.current.style.height = `${textareaRef.current.scrollHeight}px`;
    }
  }, [input]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isLoading) return;
    onSend(input);
    setInput("");
  };

  return (
    // Fixed height container, with flexbox to center the input perfectly
    <div className="absolute bottom-0 left-0 right-0 z-20 h-[110px] bg-slate-950">

      {/* Tight gradient overlay fading into the fixed height container */}
      <div className="absolute -top-12 left-0 right-0 h-12 bg-gradient-to-t from-slate-950 to-transparent pointer-events-none" />

      {/* Centering wrapper */}
      <div className="absolute inset-0 flex items-center justify-center px-4">
        <div className="w-full max-w-4xl">
          <form onSubmit={handleSubmit} className="relative flex items-end gap-2 bg-white/5 border border-white/10 rounded-2xl p-2 shadow-lg focus-within:ring-2 focus-within:ring-teal-500/50 focus-within:border-teal-500/50 transition-all duration-300 backdrop-blur-xl">
            <textarea
              ref={textareaRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); handleSubmit(e); } }}
              placeholder="Ask a question about your documents..."
              className="w-full max-h-32 min-h-[44px] bg-transparent border-0 focus:ring-0 resize-none py-3 px-4 text-sm outline-none text-white placeholder:text-slate-500"
              rows={1}
              disabled={isLoading}
            />
            <Button
              type="submit"
              size="icon"
              disabled={!input.trim() || isLoading}
              className="shrink-0 h-10 w-10 rounded-xl mb-0.5 bg-teal-600 hover:bg-teal-500 text-white shadow-[0_0_15px_rgba(20,184,166,0.4)] transition-all"
            >
              {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4 ml-0.5" />}
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}