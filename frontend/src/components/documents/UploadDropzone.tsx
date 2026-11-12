"use client";

import { useState, useRef } from "react";
import { UploadCloud, Loader2 } from "lucide-react";
import { useUploadDocument } from "@/hooks/useDocuments";
import { useToast } from "@/components/ui/use-toast";
import { cn } from "@/lib/utils";

export function UploadDropzone() {
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const { toast } = useToast();
  const { mutate: upload, isPending } = useUploadDocument();

  const handleFile = (file: File) => {
    if (!file) return;
    upload(file, {
      onSuccess: () => {
        toast({
          title: "Upload queued",
          description: `${file.name} is being processed.`,
        });
      },
      onError: (err: Error) => {
        toast({
          title: "Upload failed",
          description: err.message,
          duration: 5000,
        });
      },
    });
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        if (e.dataTransfer.files?.length) handleFile(e.dataTransfer.files[0]);
      }}
      onClick={() => fileInputRef.current?.click()}
      className={cn(
        "relative flex flex-col items-center justify-center w-full h-56 border-2 border-dashed rounded-2xl cursor-pointer transition-all duration-300 group bg-slate-900/30",
        isDragging
          ? "border-teal-400 bg-teal-500/10 scale-[1.02] shadow-[0_0_20px_rgba(20,184,166,0.2)]"
          : "border-white/10 hover:border-teal-500/50 hover:bg-white/5",
        isPending && "opacity-50 pointer-events-none"
      )}
    >
      <input
        type="file"
        ref={fileInputRef}
        className="hidden"
        accept=".pdf,.docx,.txt,.md"
        onChange={(e) => {
          if (e.target.files?.length) handleFile(e.target.files[0]);
          // Allow re-uploading the same file (otherwise the input won't fire
          // onChange again because its value hasn't changed).
          e.target.value = "";
        }}
      />

      {isPending ? (
        <div className="flex flex-col items-center text-teal-400 animate-pulse">
          <Loader2 className="w-12 h-12 mb-4 animate-spin" />
          <p className="text-sm font-semibold tracking-wide">Uploading document...</p>
        </div>
      ) : (
        <div className="flex flex-col items-center text-slate-400 z-10">
          <div className="p-4 bg-teal-500/10 rounded-2xl shadow-sm mb-5 group-hover:scale-110 group-hover:-translate-y-1 transition-transform duration-300">
            <UploadCloud className="w-8 h-8 text-teal-400" />
          </div>
          <p className="text-base font-semibold text-slate-200">Click to upload or drag and drop</p>
          <p className="text-sm text-slate-500 mt-2 font-medium">PDF, DOCX, TXT, or MD (max 50MB)</p>
        </div>
      )}
    </div>
  );
}