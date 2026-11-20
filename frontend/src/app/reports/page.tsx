"use client";

import { useState } from "react";
import { FileText, Sparkles, Loader2 } from "lucide-react";
import { useReports, useGenerateReport } from "@/hooks/useReports";
import { ReportCard } from "@/components/reports/ReportCard";
import { ReportProgress } from "@/components/reports/ReportProgress";
import { Button } from "@/components/ui/button";

const TEMPLATES = [
  { id: "", label: "Auto" },
  { id: "academic", label: "Academic" },
  { id: "business", label: "Business" },
  { id: "technical", label: "Technical" },
  { id: "executive", label: "Executive" },
  { id: "legal", label: "Legal" },
] as const;

export default function ReportsPage() {
  const [request, setRequest] = useState("");
  const [title, setTitle] = useState("");
  const [templateHint, setTemplateHint] = useState<string>("");
  const { data: reports, isLoading, isError } = useReports();
  const { state, isPending, generate, reset } = useGenerateReport();

  const handleGenerate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!request.trim() || isPending) return;
    generate({
      request: request.trim(),
      title: title.trim() || null,
      template_hint: templateHint || null,
    });
  };

  const handleNew = () => {
    reset();
    setRequest("");
    setTitle("");
    setTemplateHint("");
  };

  return (
    <div className="flex-1 overflow-y-auto p-8 relative z-10">
      <div className="max-w-5xl mx-auto space-y-8 animate-fade-in-up">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">
            Reports
          </h1>
          <p className="text-slate-400 mt-2 text-lg">
            Generate professional PDF reports from your knowledge base.
          </p>
        </div>

        <form
          onSubmit={handleGenerate}
          className="bg-white/5 border border-white/10 p-6 rounded-2xl shadow-lg backdrop-blur-sm space-y-4"
        >
          <div>
            <label className="block text-sm font-medium text-slate-300 mb-2">
              What should the report be about?
            </label>
            <textarea
              value={request}
              onChange={(e) => setRequest(e.target.value)}
              placeholder="e.g. Compare the accuracy of all models in our papers"
              rows={3}
              maxLength={2000}
              className="w-full bg-slate-900/50 border border-white/10 rounded-xl px-4 py-3 text-sm text-white placeholder:text-slate-500 outline-none focus:border-teal-500/50 focus:ring-2 focus:ring-teal-500/30 transition-all resize-none"
              disabled={isPending}
            />
            <p className="text-xs text-slate-500 mt-1 text-right">
              {request.length} / 2000
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-slate-300 mb-2">
                Report title <span className="text-slate-500">(optional)</span>
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Auto-generated from request"
                maxLength={200}
                className="w-full bg-slate-900/50 border border-white/10 rounded-xl px-4 py-3 text-sm text-white placeholder:text-slate-500 outline-none focus:border-teal-500/50 focus:ring-2 focus:ring-teal-500/30 transition-all"
                disabled={isPending}
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-300 mb-2">
                Template
              </label>
              <select
                value={templateHint}
                onChange={(e) => setTemplateHint(e.target.value)}
                className="w-full bg-slate-900/50 border border-white/10 rounded-xl px-4 py-3 text-sm text-white outline-none focus:border-teal-500/50 focus:ring-2 focus:ring-teal-500/30 transition-all"
                disabled={isPending}
              >
                {TEMPLATES.map((t) => (
                  <option key={t.id} value={t.id} className="bg-slate-900">
                    {t.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex gap-3">
            <Button
              type="submit"
              disabled={!request.trim() || isPending}
              className="gap-2"
            >
              {isPending ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  Generating...
                </>
              ) : (
                <>
                  <Sparkles className="w-4 h-4" />
                  Generate Report
                </>
              )}
            </Button>
            {(isPending || state.reportId || state.error) && (
              <Button type="button" variant="outline" onClick={handleNew}>
                New Report
              </Button>
            )}
          </div>
        </form>

        {state.reportId && (
          <div className="bg-white/5 border border-white/10 p-6 rounded-2xl shadow-lg backdrop-blur-sm">
            <h2 className="text-lg font-semibold text-white mb-4">Progress</h2>
            <ReportProgress state={state} />
          </div>
        )}

        <div className="space-y-4">
          <h2 className="text-lg font-semibold text-white">Your Reports</h2>

          {isLoading ? (
            <div className="flex flex-col items-center justify-center py-20 text-slate-500">
              <Loader2 className="w-8 h-8 animate-spin mb-4 text-teal-500" />
              <p className="font-medium">Loading reports...</p>
            </div>
          ) : isError ? (
            <div className="p-6 bg-red-500/10 text-red-400 rounded-xl border border-red-500/20">
              <p className="font-medium">
                Failed to load reports. Is the backend running?
              </p>
            </div>
          ) : !reports || reports.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-20 bg-white/5 border-2 border-dashed border-white/10 rounded-2xl text-center">
              <FileText className="w-16 h-16 text-slate-600 mb-4" />
              <h3 className="text-lg font-semibold text-slate-300">
                No reports yet
              </h3>
              <p className="text-sm text-slate-500 mt-2 max-w-sm">
                Generate your first report above to turn your knowledge base
                into a professional PDF.
              </p>
            </div>
          ) : (
            <div className="grid gap-3">
              {reports.map((r) => (
                <ReportCard key={r.id} report={r} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}