"use client";

import {
  Check,
  Brain,
  Search,
  Palette,
  Sparkles,
  FileText,
  Download,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { ReportGenerationState } from "@/hooks/useReports";
import { api } from "@/lib/api";

const STAGES = [
  { id: "planning", label: "Planning", icon: Brain },
  { id: "researching", label: "Researching", icon: Search },
  { id: "designing", label: "Designing", icon: Palette },
  { id: "rendering", label: "Rendering", icon: Sparkles },
] as const;

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function ReportProgress({ state }: { state: ReportGenerationState }) {
  const currentIdx = STAGES.findIndex((s) => s.id === state.stage);

  if (state.error) {
    return (
      <div className="p-4 bg-red-500/10 border border-red-500/20 rounded-xl">
        <p className="text-sm text-red-300">
          <span className="font-semibold">Generation failed:</span> {state.error}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 p-2 bg-slate-900/60 backdrop-blur-md border border-white/10 rounded-2xl">
        {STAGES.map((stage, idx) => {
          const done = idx < currentIdx || state.stage === "ready";
          const active = idx === currentIdx && state.stage !== "ready";
          return (
            <div key={stage.id} className="flex items-center">
              <div
                className={cn(
                  "flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-medium transition-all",
                  active &&
                    "bg-teal-500/20 text-teal-300 shadow-[0_0_10px_rgba(20,184,166,0.2)]",
                  done && "text-slate-400",
                  !active && !done && "text-slate-600"
                )}
              >
                {done ? (
                  <Check className="w-3.5 h-3.5 text-emerald-400" />
                ) : (
                  <stage.icon
                    className={cn("w-3.5 h-3.5", active && "animate-pulse")}
                  />
                )}
                {stage.label}
              </div>
              {idx < STAGES.length - 1 && (
                <div
                  className={cn(
                    "w-4 h-[2px]",
                    done ? "bg-emerald-500/50" : "bg-white/10"
                  )}
                />
              )}
            </div>
          );
        })}
      </div>

      {state.plan && (
        <div className="p-4 bg-white/5 border border-white/10 rounded-xl">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">
            Planned Sections
          </p>
          <ul className="space-y-1 text-sm text-slate-300">
            {state.plan.map((s, i) => (
              <li
                key={i}
                style={{ paddingLeft: `${Math.max(0, s.level - 1) * 16}px` }}
              >
                {s.level > 1 ? "↳ " : ""}
                {s.title}
              </li>
            ))}
          </ul>
        </div>
      )}

      {state.design && (
        <div className="p-4 bg-white/5 border border-white/10 rounded-xl">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">
            Design
          </p>
          <div className="flex items-center gap-3 text-sm text-slate-300">
            <span className="capitalize">{state.design.template}</span>
            <div className="flex gap-1">
              {(["primary", "secondary", "accent"] as const).map((key) => {
                const color = state.design!.colors[key];
                if (!color) return null;
                return (
                  <span
                    key={key}
                    className="w-4 h-4 rounded border border-white/20"
                    style={{ backgroundColor: color }}
                    title={`${key}: ${color}`}
                  />
                );
              })}
            </div>
          </div>
        </div>
      )}

      {state.ready && state.reportId && (
        <div className="p-4 bg-emerald-500/10 border border-emerald-500/20 rounded-xl flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-semibold text-emerald-300">
              Report ready
            </p>
            <p className="text-xs text-emerald-400/80 mt-1">
              {state.ready.page_count} page
              {state.ready.page_count === 1 ? "" : "s"} ·{" "}
              {formatSize(state.ready.size_bytes)}
            </p>
          </div>
          <a
            href={api.reportDownloadUrl(state.reportId)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 h-10 px-4 rounded-xl text-sm font-medium bg-emerald-600/20 text-emerald-200 border border-emerald-500/30 hover:bg-emerald-600/30 transition-all shrink-0"
          >
            <Download className="w-4 h-4" />
            Download
          </a>
        </div>
      )}
    </div>
  );
}