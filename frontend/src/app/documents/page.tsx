"use client";

import { UploadDropzone } from "@/components/documents/UploadDropzone";
import { DocumentCard } from "@/components/documents/DocumentCard";
import { useDocuments } from "@/hooks/useDocuments";
import { FileText, Loader2, Database, CheckCircle2, Clock } from "lucide-react";

export default function DocumentsPage() {
  const { data, isLoading, isError } = useDocuments();

  const totalDocs = data?.items.length || 0;
  const readyDocs = data?.items.filter(d => d.status === "indexed").length || 0;
  const processingDocs = data?.items.filter(d => ["queued", "parsing", "embedding"].includes(d.status)).length || 0;

  return (
    <div className="flex-1 overflow-y-auto p-8 relative z-10">
      <div className="max-w-5xl mx-auto space-y-8 animate-fade-in-up">

        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Knowledge Base</h1>
          <p className="text-slate-400 mt-2 text-lg">Upload and manage the documents your agents will analyze.</p>
        </div>

        {/* Stats */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="p-6 bg-white/5 border border-white/10 rounded-2xl shadow-lg flex items-center gap-4 backdrop-blur-sm">
            <div className="p-3 bg-teal-500/20 rounded-xl"><Database className="w-6 h-6 text-teal-400" /></div>
            <div><p className="text-sm font-medium text-slate-400">Total Documents</p><p className="text-2xl font-bold text-white">{totalDocs}</p></div>
          </div>
          <div className="p-6 bg-white/5 border border-white/10 rounded-2xl shadow-lg flex items-center gap-4 backdrop-blur-sm">
            <div className="p-3 bg-emerald-500/20 rounded-xl"><CheckCircle2 className="w-6 h-6 text-emerald-400" /></div>
            <div><p className="text-sm font-medium text-slate-400">Ready for AI</p><p className="text-2xl font-bold text-white">{readyDocs}</p></div>
          </div>
          <div className="p-6 bg-white/5 border border-white/10 rounded-2xl shadow-lg flex items-center gap-4 backdrop-blur-sm">
            <div className="p-3 bg-amber-500/20 rounded-xl"><Clock className="w-6 h-6 text-amber-400" /></div>
            <div><p className="text-sm font-medium text-slate-400">Processing</p><p className="text-2xl font-bold text-white">{processingDocs}</p></div>
          </div>
        </div>

        {/* Upload */}
        <div className="bg-white/5 border border-white/10 p-6 rounded-2xl shadow-lg backdrop-blur-sm">
          <h2 className="text-lg font-semibold text-white mb-4">Upload New Document</h2>
          <UploadDropzone />
        </div>

        {/* List */}
        <div className="space-y-4">
          <h2 className="text-lg font-semibold text-white">Your Documents</h2>

          {isLoading ? (
            <div className="flex flex-col items-center justify-center py-20 text-slate-500">
              <Loader2 className="w-8 h-8 animate-spin mb-4 text-teal-500" />
              <p className="font-medium">Syncing Knowledge Base...</p>
            </div>
          ) : isError ? (
            <div className="p-6 bg-red-500/10 text-red-400 rounded-xl border border-red-500/20 flex items-center gap-3">
              <p className="font-medium">Failed to load documents. Is the backend running?</p>
            </div>
          ) : data?.items.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-20 bg-white/5 border-2 border-dashed border-white/10 rounded-2xl text-center">
              <FileText className="w-16 h-16 text-slate-600 mb-4" />
              <h3 className="text-lg font-semibold text-slate-300">No documents yet</h3>
              <p className="text-sm text-slate-500 mt-2 max-w-sm">Upload your first PDF, DOCX, or TXT file above to start chatting with your data.</p>
            </div>
          ) : (
            <div className="grid gap-3">
              {data?.items.map((doc) => (
                <DocumentCard key={doc.id} doc={doc} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}