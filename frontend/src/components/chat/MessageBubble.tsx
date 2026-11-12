"use client";

import React, { ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Message } from "@/hooks/useChat";
import { User, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";
import { Citation } from "@/lib/api";

const CITATION_REGEX = /[\[【]([^,]+?),\s*p\.\s*(\d+)[\]】]/g;
const FILE_EXT = /\.(pdf|docx|txt|md)$/i;

/**
 * Strip the file extension and lowercase for comparison.
 * "Report.PDF" -> "report"
 * "notes.docx" -> "notes"
 */
function normalizeName(s: string): string {
  return s.toLowerCase().replace(FILE_EXT, "").trim();
}

export function MessageBubble({
  message,
  onCitationClick,
}: {
  message: Message;
  onCitationClick: (citation: Citation) => void;
}) {
  const isUser = message.role === "user";

  /**
   * Locate the real citation for a given (docName, page) pair.
   *
   * Order of preference:
   *   1. Exact normalized-name match (lowercase, extension stripped)
   *   2. Exact doc_id match
   *
   * NOTE: substring fallback was removed to stay consistent with the
   * backend's CitationVerifier. The backend strips any citation that
   * doesn't match exactly, so honoring a substring-only match here
   * would surface phantom citations the backend already rejected.
   */
  const findCitation = (docName: string, page: number): Citation | undefined => {
    if (!message.citations || !Number.isFinite(page)) return undefined;

    const docBase = normalizeName(docName);
    if (!docBase) return undefined;

    // 1. Exact normalized-name match
    const exact = message.citations.find(
      (c) => normalizeName(c.doc_name) === docBase && c.page === page
    );
    if (exact) return exact;

    // 2. Exact doc_id match
    return message.citations.find(
      (c) => c.doc_id === docName && c.page === page
    );
  };

  const processText = (text: string): ReactNode[] => {
    const parts = text.split(CITATION_REGEX);
    const result: ReactNode[] = [];

    for (let i = 0; i < parts.length; i++) {
      const slot = i % 3;

      if (slot === 0) {
        if (parts[i]) result.push(parts[i]);
        continue;
      }

      if (slot === 1) {
        const docName = parts[i].trim();
        const page = parseInt(parts[i + 1], 10);
        const citation = findCitation(docName, page);

        if (citation) {
          result.push(
            <button
              key={`cite-${i}`}
              type="button"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                onCitationClick(citation);
              }}
              className="inline-flex items-center gap-1 mx-1 px-2 py-0.5 text-xs font-semibold text-teal-300 bg-teal-900/30 border border-teal-700/50 rounded-md hover:bg-teal-800/50 hover:text-teal-200 transition-colors align-baseline shadow-[0_0_10px_rgba(20,184,166,0.1)] whitespace-normal"
              title="Click to view source"
            >
              📄 {citation.doc_name} (p. {citation.page})
            </button>
          );
        }
        // No matching citation: drop. Backend already stripped it via
        // the correction event, so this is defense-in-depth for the
        // race window between streaming and correction.
      }
      i++;
    }

    return result;
  };

  const processChildren = (children: ReactNode): ReactNode => {
    return React.Children.map(children, (child) => {
      if (typeof child === "string") {
        return processText(child);
      }
      return child;
    });
  };

  return (
    <div
      className={cn(
        "flex w-full mb-8 animate-fade-in-up",
        isUser ? "justify-end" : "justify-start"
      )}
    >
      <div
        className={cn(
          "flex gap-4 max-w-[85%] break-words",
          isUser ? "flex-row-reverse" : "flex-row"
        )}
      >
        <div
          className={cn(
            "flex items-center justify-center w-9 h-9 rounded-xl shrink-0 mt-1 shadow-sm",
            isUser
              ? "bg-slate-700 text-slate-300"
              : "bg-gradient-to-br from-teal-400 to-teal-600 text-white shadow-[0_0_15px_rgba(20,184,166,0.3)]"
          )}
        >
          {isUser ? <User className="w-5 h-5" /> : <Sparkles className="w-5 h-5" />}
        </div>

        <div
          className={cn(
            "px-6 py-4 rounded-3xl text-[15px] leading-relaxed shadow-sm overflow-hidden",
            isUser
              ? "bg-slate-800 text-white rounded-tr-md border border-slate-700/50"
              : "bg-white/5 backdrop-blur-md border border-white/10 text-slate-200 rounded-tl-md"
          )}
        >
          {isUser ? (
            <p className="whitespace-pre-wrap">{message.content}</p>
          ) : (
            <div
              className="prose prose-invert prose-sm md:prose-base max-w-none
                         prose-table:w-full prose-table:border prose-table:border-white/20 prose-table:rounded-lg prose-table:overflow-hidden
                         prose-th:bg-white/10 prose-th:p-3 prose-th:border prose-th:border-white/20 prose-th:text-left
                         prose-td:p-3 prose-td:border prose-td:border-white/10
                         break-words"
            >
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={{
                  p: ({ children }) => (
                    <p className="whitespace-pre-wrap">{processChildren(children)}</p>
                  ),
                  li: ({ children }) => <li>{processChildren(children)}</li>,
                  td: ({ children }) => <td>{processChildren(children)}</td>,
                  th: ({ children }) => <th>{processChildren(children)}</th>,
                }}
              >
                {message.content}
              </ReactMarkdown>
            </div>
          )}

          {!isUser && message.tools_used && message.tools_used.length > 0 && (
            <div className="mt-3 pt-3 border-t border-white/10 flex items-center gap-2 flex-wrap">
              <span className="text-xs font-medium text-slate-500">Tools Used:</span>
              {message.tools_used.map((tool) => (
                <span
                  key={tool}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-800/50 border border-slate-700 text-xs font-semibold text-slate-300"
                >
                  {tool === "calculator" && "🧮 Calculator"}
                  {tool === "table_extractor" && "📊 Table Extractor"}
                  {tool === "document_comparison" && "🔀 Doc Comparison"}
                  {tool === "data_analysis" && "📈 Data Analysis"}
                  {![
                    "calculator",
                    "table_extractor",
                    "document_comparison",
                    "data_analysis",
                  ].includes(tool) && `🛠️ ${tool}`}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}