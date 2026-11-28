import { X, BookOpen, Quote } from "lucide-react";
import { Citation } from "@/lib/api";
import { Button } from "@/components/ui/button";

export function EvidencePanel({ citation, onClose }: { citation: Citation | null; onClose: () => void; }) {
  if (!citation) return null;

  return (
    <>
      <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-40 transition-opacity" onClick={onClose} />

      <div className="fixed right-0 top-0 bottom-0 w-full max-w-md bg-slate-900/95 backdrop-blur-xl border-l border-white/10 shadow-2xl z-50 animate-slide-in-right flex flex-col">
        <div className="flex items-center justify-between p-6 border-b border-white/10">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-teal-500/20 rounded-lg"><BookOpen className="w-5 h-5 text-teal-400" /></div>
            <div>
              <h2 className="font-bold text-white">Document Source</h2>
              <p className="text-xs text-teal-400/80 font-mono mt-1 truncate max-w-[200px]" title={citation.doc_name}>
                {citation.doc_name}
              </p>
            </div>
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} className="rounded-full text-slate-400 hover:text-white hover:bg-white/10">
            <X className="w-5 h-5" />
          </Button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          <div className="flex items-center gap-4">
            <div className="flex-1 p-4 bg-white/5 rounded-xl border border-white/10">
              <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1">Page</h3>
              <span className="text-slate-200 font-medium">{citation.page}</span>
            </div>
            {citation.section && (
              <div className="flex-1 p-4 bg-white/5 rounded-xl border border-white/10">
                <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1">Section</h3>
                <span className="text-slate-200 font-medium truncate block">{citation.section}</span>
              </div>
            )}
          </div>

          <div>
            <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">Extracted Text</h3>
            <div className="relative p-6 bg-teal-900/20 rounded-xl border border-teal-500/20">
              <Quote className="absolute top-4 left-4 w-6 h-6 text-teal-500/20" />
              <p className="relative z-10 text-slate-300 italic leading-relaxed whitespace-pre-wrap">
                "{citation.quote}"
              </p>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}