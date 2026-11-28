"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  MessageSquare,
  FileText,
  Sparkles,
  Activity,
  Plus,
  Trash2,
  FileBarChart,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useEffect, useState } from "react";
import { useChatHistory } from "@/providers/ChatProvider";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type HealthState = "checking" | "ok" | "degraded" | "down";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [health, setHealth] = useState<HealthState>("checking");
  const { conversations, activeId, setActiveId, createNewChat, deleteChat } =
    useChatHistory();

  useEffect(() => {
    let cancelled = false;

    const checkHealth = async () => {
      try {
        const data = await api.getHealth();
        if (cancelled) return;
        setHealth(data.status === "ok" ? "ok" : "degraded");
      } catch {
        if (cancelled) return;
        setHealth("down");
      }
    };

    checkHealth();
    const interval = window.setInterval(checkHealth, 30_000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  const handleNewChat = () => {
    createNewChat();
    if (pathname !== "/chat") router.push("/chat");
  };

  const handleSelectChat = (id: string) => {
    setActiveId(id);
    if (pathname !== "/chat") router.push("/chat");
  };

  const healthDot =
    health === "checking"
      ? "bg-slate-500 animate-pulse"
      : health === "ok"
      ? "bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.6)]"
      : health === "degraded"
      ? "bg-amber-500 shadow-[0_0_8px_rgba(245,158,11,0.6)]"
      : "bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.6)]";

  const healthLabel =
    health === "checking"
      ? "Checking..."
      : health === "ok"
      ? "Systems Online"
      : health === "degraded"
      ? "Partial Service"
      : "Backend Offline";

  return (
    <div className="flex h-screen font-sans selection:bg-teal-500/30 overflow-hidden">
      <aside className="w-72 border-r border-white/5 bg-slate-950/40 backdrop-blur-2xl flex flex-col z-20 shadow-[4px_0_24px_rgba(0,0,0,0.2)]">
        <div className="h-16 flex items-center px-6 border-b border-white/5">
          <div className="flex items-center justify-center w-8 h-8 rounded-xl bg-gradient-to-br from-teal-400 to-teal-600 shadow-[0_0_15px_rgba(20,184,166,0.4)] mr-3">
            <Sparkles className="h-5 w-5 text-white" />
          </div>
          <span className="font-bold text-lg tracking-tight text-white">
            Cortex
          </span>
        </div>

        <div className="p-4">
          <Button
            onClick={handleNewChat}
            className="w-full justify-start gap-2 bg-teal-600/20 text-teal-300 border border-teal-500/30 hover:bg-teal-600/30 hover:text-teal-200 shadow-[0_0_15px_rgba(20,184,166,0.1)] transition-all"
          >
            <Plus className="h-4 w-4" /> New Conversation
          </Button>
        </div>

        <nav className="px-4 space-y-1">
          <Link
            href="/chat"
            className={cn(
              "flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-all",
              pathname === "/chat"
                ? "bg-white/10 text-white"
                : "text-slate-400 hover:text-white hover:bg-white/5"
            )}
          >
            <MessageSquare className="h-4 w-4" /> Agent Chat
          </Link>
          <Link
            href="/documents"
            className={cn(
              "flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-all",
              pathname === "/documents"
                ? "bg-white/10 text-white"
                : "text-slate-400 hover:text-white hover:bg-white/5"
            )}
          >
            <FileText className="h-4 w-4" /> Knowledge Base
          </Link>
          <Link
            href="/reports"
            className={cn(
              "flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-all",
              pathname === "/reports"
                ? "bg-white/10 text-white"
                : "text-slate-400 hover:text-white hover:bg-white/5"
            )}
          >
            <FileBarChart className="h-4 w-4" /> Reports
          </Link>
        </nav>

        <div className="flex-1 overflow-y-auto px-4 py-6">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3 px-3">
            Recent
          </p>
          <div className="space-y-1">
            {conversations.map((c) => (
              <div
                key={c.id}
                onClick={() => handleSelectChat(c.id)}
                className={cn(
                  "group flex items-center justify-between px-3 py-2 rounded-lg text-sm cursor-pointer transition-all",
                  activeId === c.id
                    ? "bg-teal-500/10 text-teal-200 border border-teal-500/20"
                    : "text-slate-400 hover:text-slate-200 hover:bg-white/5"
                )}
              >
                <span className="truncate pr-2">{c.title}</span>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    deleteChat(c.id);
                  }}
                  className="opacity-0 group-hover:opacity-100 text-slate-500 hover:text-red-400 transition-opacity"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
            {conversations.length === 0 && (
              <p className="text-sm text-slate-600 px-3 italic">
                No history yet.
              </p>
            )}
          </div>
        </div>

        <div className="p-4 border-t border-white/5">
          <div className="px-3 py-3 rounded-xl bg-white/5 border border-white/5">
            <div className="flex items-center gap-2 mb-2">
              <Activity className="w-4 h-4 text-slate-400" />
              <span className="text-xs font-semibold text-slate-300">
                System Status
              </span>
            </div>
            <div className="flex items-center gap-2">
              <div className={cn("w-2 h-2 rounded-full", healthDot)} />
              <span className="text-xs text-slate-400">{healthLabel}</span>
            </div>
          </div>
        </div>
      </aside>

      <main className="flex-1 flex flex-col min-w-0 overflow-hidden relative">
        {children}
      </main>
    </div>
  );
}