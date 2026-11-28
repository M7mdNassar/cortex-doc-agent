"use client";

import { useState, useRef, useEffect } from "react";
import {
  Send,
  Loader2,
  Mic,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { cn } from "@/lib/utils";

type InputBarProps = {
  onSend: (m: string) => void;
  isLoading: boolean;
  /** Optional — when provided, enables the microphone button. */
  onVoiceTranscript?: (blob: Blob) => Promise<string | null>;
  /** Optional — when provided, enables the TTS toggle. */
  ttsEnabled?: boolean;
  onToggleTts?: () => void;
};

export function InputBar({
  onSend,
  isLoading,
  onVoiceTranscript,
  ttsEnabled,
  onToggleTts,
}: InputBarProps) {
  const [input, setInput] = useState("");
  const [isTranscribing, setIsTranscribing] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const {
    state: recorderState,
    duration,
    start: startRecording,
    stop: stopRecording,
    cancel: cancelRecording,
    reset: resetRecorder,
    error: recorderError,
  } = useVoiceRecorder();

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "inherit";
      textareaRef.current.style.height = `${textareaRef.current.scrollHeight}px`;
    }
  }, [input]);

  useEffect(() => {
    if (recorderError) {
      const t = window.setTimeout(resetRecorder, 5000);
      return () => window.clearTimeout(t);
    }
  }, [recorderError, resetRecorder]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isLoading) return;
    onSend(input);
    setInput("");
  };

  const handleMicClick = async () => {
    if (!onVoiceTranscript) return;
    if (recorderState === "recording") {
      const blob = await stopRecording();
      if (!blob) return;
      setIsTranscribing(true);
      try {
        const text = await onVoiceTranscript(blob);
        if (text && text.trim()) {
          setInput((prev) => (prev ? `${prev} ${text}` : text));
          textareaRef.current?.focus();
        }
      } finally {
        setIsTranscribing(false);
      }
      return;
    }
    resetRecorder();
    try {
      await startRecording();
    } catch {
      /* error surfaced by hook */
    }
  };

  const isRecording = recorderState === "recording";
  const isBusy = isLoading || isTranscribing || recorderState === "requesting";

  return (
    <div className="absolute bottom-0 left-0 right-0 z-20 h-[110px] bg-slate-950">
      <div className="absolute -top-12 left-0 right-0 h-12 bg-gradient-to-t from-slate-950 to-transparent pointer-events-none" />

      <div className="absolute inset-0 flex items-center justify-center px-4">
        <div className="w-full max-w-4xl">
          {isRecording ? (
            <div className="relative flex items-center gap-3 bg-red-500/10 border border-red-500/30 rounded-2xl p-2 shadow-lg backdrop-blur-xl">
              <div className="flex items-center gap-3 px-4 flex-1">
                <span className="relative flex h-3 w-3">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75" />
                  <span className="relative inline-flex rounded-full h-3 w-3 bg-red-500" />
                </span>
                <span className="text-sm text-red-200 font-medium">
                  Recording {formatDuration(duration)}
                </span>
              </div>
              <Button
                variant="ghost"
                size="icon"
                onClick={cancelRecording}
                className="text-slate-300 hover:text-white hover:bg-white/10 rounded-xl"
                aria-label="Cancel recording"
              >
                <X className="w-4 h-4" />
              </Button>
              <Button
                onClick={handleMicClick}
                className="shrink-0 h-10 gap-2 rounded-xl bg-teal-600 hover:bg-teal-500 text-white"
              >
                <Send className="w-4 h-4" />
                Use transcript
              </Button>
            </div>
          ) : (
            <form
              onSubmit={handleSubmit}
              className="relative flex items-end gap-2 bg-white/5 border border-white/10 rounded-2xl p-2 shadow-lg focus-within:ring-2 focus-within:ring-teal-500/50 focus-within:border-teal-500/50 transition-all duration-300 backdrop-blur-xl"
            >
              {onToggleTts && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={onToggleTts}
                  className={cn(
                    "shrink-0 h-10 w-10 rounded-xl mb-0.5",
                    ttsEnabled
                      ? "text-teal-300 hover:bg-teal-500/10"
                      : "text-slate-500 hover:text-slate-300 hover:bg-white/5"
                  )}
                  title={ttsEnabled ? "Voice replies on" : "Voice replies off"}
                  aria-label={
                    ttsEnabled
                      ? "Disable voice replies"
                      : "Enable voice replies"
                  }
                >
                  {ttsEnabled ? (
                    <Volume2 className="w-4 h-4" />
                  ) : (
                    <VolumeX className="w-4 h-4" />
                  )}
                </Button>
              )}

              <textarea
                ref={textareaRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSubmit(e);
                  }
                }}
                placeholder="Ask a question about your documents..."
                className="w-full max-h-32 min-h-[44px] bg-transparent border-0 focus:ring-0 resize-none py-3 px-4 text-sm outline-none text-white placeholder:text-slate-500"
                rows={1}
                disabled={isBusy}
              />

              {onVoiceTranscript && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={handleMicClick}
                  disabled={isBusy}
                  className={cn(
                    "shrink-0 h-10 w-10 rounded-xl mb-0.5",
                    recorderState === "error"
                      ? "text-red-400 hover:bg-red-500/10"
                      : "text-slate-400 hover:text-teal-300 hover:bg-teal-500/10"
                  )}
                  title={recorderError || "Record a voice question"}
                  aria-label="Record voice"
                >
                  {isTranscribing || recorderState === "requesting" ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Mic className="w-4 h-4" />
                  )}
                </Button>
              )}

              <Button
                type="submit"
                size="icon"
                disabled={!input.trim() || isLoading}
                className="shrink-0 h-10 w-10 rounded-xl mb-0.5 bg-teal-600 hover:bg-teal-500 text-white shadow-[0_0_15px_rgba(20,184,166,0.4)] transition-all"
              >
                {isLoading ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4 ml-0.5" />
                )}
              </Button>
            </form>
          )}

          {recorderError && !isRecording && (
            <p className="mt-2 text-xs text-red-400 text-center">
              {recorderError}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${s.toString().padStart(2, "0")}`;
}