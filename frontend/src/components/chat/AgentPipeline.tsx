import { Search, Brain, Sparkles, Check } from "lucide-react";
import { cn } from "@/lib/utils";
import { AgentStage } from "@/hooks/useChat";

export function AgentPipeline({ stage }: { stage: AgentStage }) {
  if (stage === "idle") return null;

  const steps = [
    { id: "retrieving", label: "Searching Knowledge Base", icon: Search, active: stage === "retrieving", done: stage === "analyzing" || stage === "answering" },
    { id: "analyzing", label: "Analyzing & Calculating", icon: Brain, active: stage === "analyzing", done: stage === "answering" },
    { id: "answering", label: "Drafting Answer", icon: Sparkles, active: stage === "answering", done: false },
  ];

  return (
    <div className="flex justify-center mb-8 animate-fade-in-up w-full">
      <div className="inline-flex items-center gap-2 p-2 bg-slate-900/80 backdrop-blur-md border border-white/10 rounded-2xl shadow-lg">
        {steps.map((step, idx) => (
          <div key={step.id} className="flex items-center">
            <div className={cn(
              "flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium transition-all duration-300",
              step.active ? "bg-teal-500/20 text-teal-300 shadow-[0_0_10px_rgba(20,184,166,0.2)]" :
              step.done ? "text-slate-400" :
              "text-slate-600"
            )}>
              {step.done ? <Check className="w-4 h-4 text-emerald-400" /> : <step.icon className={cn("w-4 h-4", step.active && "animate-pulse")} />}
              {step.label}
            </div>
            {idx < steps.length - 1 && (
              <div className={cn("w-8 h-[2px] mx-1", step.done ? "bg-emerald-500/50" : "bg-white/10")} />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}