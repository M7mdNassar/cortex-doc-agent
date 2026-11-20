"use client";

import {
  FileText,
  Loader2,
  XCircle,
  CheckCircle2,
  Clock,
  Download,
} from "lucide-react";
import { Report, ReportStatus, api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const STATUS_LABELS: Record<ReportStatus, string> = {
  pending: "Queued",
  planning: "Planning",
  researching: "Researching",
  designing: "Designing",
  rendering: "Rendering",
  ready: "Ready",
  failed: "Failed",
};

function StatusBadge({ status }: { status: ReportStatus }) {
  switch (status) {
    case "pending":
    case "planning":
    case "researching":
    case "designing":
    case "rendering":
      return (
        <Badge variant="outline" className="text-teal-300 border-teal-700 bg-teal-900/50">
          <Loader2 className="w-3 h-3 mr-1 animate-spin" />
          {STATUS_LABELS[status]}
        </Badge>
      );
    case "ready":
      return (
        <Badge variant="outline" className="text-emerald-300 border-emerald-700 bg-emerald-900/50">
          <CheckCircle2 className="w-3 h-3 mr-1" /> {STATUS_LABELS[status]}
        </Badge>
      );
    case "failed":
      return (
        <Badge variant="outline" className="text-red-300 border-red-700 bg-red-900/50">
          <XCircle className="w-3 h-3 mr-1" /> {STATUS_LABELS[status]}
        </Badge>
      );
  }
}

function formatSize(bytes: number | null): string {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function ReportCard({ report }: { report: Report }) {
  const isReady = report.status === "ready";

  return (
    <div className="group flex items-center justify-between p-4 bg-white/5 border border-white/10 rounded-2xl hover:bg-white/10 hover:border-teal-500/30 transition-all duration-300 animate-fade-in-up backdrop-blur-sm">
      <div className="flex items-center gap-5 overflow-hidden min-w-0">
        <div className="p-3.5 bg-slate-800 rounded-xl shrink-0 group-hover:scale-105 transition-transform border border-white/5">
          <FileText className="w-6 h-6 text-teal-400" />
        </div>
        <div className="truncate min-w-0">
          <p className="font-semibold text-slate-200 truncate text-sm" title={report.title}>
            {report.title}
          </p>
          <div className="text-xs text-slate-500 mt-1 font-mono flex items-center gap-2 flex-wrap">
            <span>{new Date(report.created_at).toLocaleString()}</span>
            {report.template && (
              <>
                <span className="text-slate-700">·</span>
                <span className="capitalize">{report.template}</span>
              </>
            )}
            {report.page_count != null && (
              <>
                <span className="text-slate-700">·</span>
                <span>
                  {report.page_count} page{report.page_count === 1 ? "" : "s"}
                </span>
              </>
            )}
            {report.size_bytes != null && (
              <>
                <span className="text-slate-700">·</span>
                <span>{formatSize(report.size_bytes)}</span>
              </>
            )}
          </div>
          {report.status === "failed" && report.error_message && (
            <p
              className="text-xs text-red-400/80 mt-1.5 truncate"
              title={report.error_message}
            >
              {report.error_message}
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-4 shrink-0">
        <StatusBadge status={report.status} />
        <div className="w-px h-8 bg-white/10" />
        {isReady ? (
          <a
            href={api.reportDownloadUrl(report.id)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center justify-center gap-2 h-10 px-4 rounded-xl text-sm font-medium bg-teal-600/20 text-teal-300 border border-teal-500/30 hover:bg-teal-600/30 hover:text-teal-200 transition-all"
          >
            <Download className="w-4 h-4" />
            Download
          </a>
        ) : (
          <Button
            variant="ghost"
            size="icon"
            disabled
            className="opacity-40 cursor-not-allowed"
          >
            <Clock className="w-4 h-4 text-slate-500" />
          </Button>
        )}
      </div>
    </div>
  );
}