import { FileText, Trash2, Loader2, Image as ImageIcon } from "lucide-react";
import { Document } from "@/lib/api";
import { IngestionStatusBadge } from "./IngestionStatusBadge";
import { useDeleteDocument } from "@/hooks/useDocuments";
import { useToast } from "@/components/ui/use-toast";
import { Button } from "@/components/ui/button";

const IMAGE_EXT = /\.(png|jpe?g|webp|tiff?|bmp)$/i;

export function DocumentCard({ doc }: { doc: Document }) {
  const { toast } = useToast();
  const { mutate: deleteDoc, isPending: isDeleting } = useDeleteDocument();

  const handleDelete = () => {
    deleteDoc(doc.id, {
      onSuccess: () => {
        toast({
          title: "Document deleted",
          description: `${doc.name} was removed.`,
        });
      },
      onError: (err: Error) => {
        toast({
          title: "Delete failed",
          description: err.message,
          duration: 5000,
        });
      },
    });
  };

  const isImage = IMAGE_EXT.test(doc.name);

  return (
    <div className="group flex items-center justify-between p-4 bg-white/5 border border-white/10 rounded-2xl hover:bg-white/10 hover:border-teal-500/30 transition-all duration-300 animate-fade-in-up backdrop-blur-sm">
      <div className="flex items-center gap-5 overflow-hidden min-w-0">
        <div className="p-3.5 bg-slate-800 rounded-xl shrink-0 group-hover:scale-105 transition-transform border border-white/5">
          {isImage ? (
            <ImageIcon className="w-6 h-6 text-teal-400" />
          ) : (
            <FileText className="w-6 h-6 text-teal-400" />
          )}
        </div>
        <div className="truncate min-w-0">
          <p className="font-semibold text-slate-200 truncate text-sm">
            {doc.name}
          </p>
          <div className="flex items-center gap-2 mt-1 flex-wrap">
            <p className="text-xs text-slate-500 font-mono bg-slate-800/50 inline-block px-2 py-0.5 rounded-md border border-white/5">
              ID: {doc.id.slice(0, 8)}...
            </p>
            {isImage && (
              <span className="text-[10px] uppercase tracking-wider font-semibold text-teal-400/80 bg-teal-500/10 px-2 py-0.5 rounded-md border border-teal-500/20">
                OCR
              </span>
            )}
          </div>
          {doc.status === "failed" && doc.error_message && (
            <p
              className="text-xs text-red-400/80 mt-1.5 truncate"
              title={doc.error_message}
            >
              {doc.error_message}
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-6 shrink-0">
        <IngestionStatusBadge status={doc.status} />
        <div className="w-px h-8 bg-white/10" />
        <Button
          variant="ghost"
          size="icon"
          className="text-slate-500 hover:text-red-400 hover:bg-red-500/10 rounded-xl transition-colors"
          onClick={handleDelete}
          disabled={isDeleting}
        >
          {isDeleting ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <Trash2 className="w-4 h-4" />
          )}
        </Button>
      </div>
    </div>
  );
}