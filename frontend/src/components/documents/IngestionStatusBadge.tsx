import { Badge } from "@/components/ui/badge";
import { Loader2, CheckCircle2, XCircle, Clock } from "lucide-react";
import { Document } from "@/lib/api";

export function IngestionStatusBadge({ status }: { status: Document["status"] }) {
  switch (status) {
    case "queued":
      return (
        <Badge variant="outline" className="text-slate-300 border-slate-600 bg-slate-800">
          <Clock className="w-3 h-3 mr-1" /> Queued
        </Badge>
      );
    case "parsing":
    case "embedding":
      return (
        <Badge variant="outline" className="text-teal-300 border-teal-700 bg-teal-900/50">
          <Loader2 className="w-3 h-3 mr-1 animate-spin" /> Processing
        </Badge>
      );
    case "indexed":
      return (
        <Badge variant="outline" className="text-emerald-300 border-emerald-700 bg-emerald-900/50">
          <CheckCircle2 className="w-3 h-3 mr-1" /> Ready
        </Badge>
      );
    case "failed":
      return (
        <Badge variant="outline" className="text-red-300 border-red-700 bg-red-900/50">
          <XCircle className="w-3 h-3 mr-1" /> Failed
        </Badge>
      );
    default:
      return <Badge variant="outline" className="text-slate-300 border-slate-600">{status}</Badge>;
  }
}