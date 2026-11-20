"use client";

import React, { ReactElement, ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkBreaks from "remark-breaks";
import { Message } from "@/hooks/useChat";
import { User, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";
import { Citation } from "@/lib/api";

const CITATION_REGEX = /[\[【]([^,]+?),\s*p\.\s*(\d+)[\]】]/g;
const FILE_EXT = /\.(pdf|docx|txt|md)$/i;

/**
 * Elements whose text must NOT be scanned for citations.
 *  - code / pre : literal code blocks
 *  - a          : nesting <button> inside <a> is invalid HTML
 */
const SKIP_RECURSION = new Set(["code", "pre", "a"]);

function normalizeName(s: string): string {
  return s.toLowerCase().replace(FILE_EXT, "").trim();
}

function citationEmoji(filename: string): string {
  return /\.(png|jpe?g|webp|tiff?|bmp)$/i.test(filename) ? "🖼️" : "📄";
}

export function MessageBubble({
  message,
  activeCitation,
  onCitationClick,
}: {
  message: Message;
  activeCitation: Citation | null;
  onCitationClick: (citation: Citation) => void;
}) {
  const isUser = message.role === "user";

  const findCitation = (docName: string, page: number): Citation | undefined => {
    if (!message.citations || !Number.isFinite(page)) return undefined;
    const docBase = normalizeName(docName);
    if (!docBase) return undefined;

    const exact = message.citations.find(
      (c) => normalizeName(c.doc_name) === docBase && c.page === page
    );
    if (exact) return exact;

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
          const isActive =
            activeCitation?.chunk_id === citation.chunk_id &&
            activeCitation?.page === citation.page;

          result.push(
            <button
              key={`cite-${i}`}
              type="button"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                onCitationClick(citation);
              }}
              className={cn(
                "inline-flex items-center gap-1 mx-1 px-2 py-0.5 text-xs font-semibold rounded-md transition-all align-baseline whitespace-normal border",
                isActive
                  ? "bg-teal-500/40 border-teal-400 text-white shadow-[0_0_15px_rgba(20,184,166,0.4)] scale-105"
                  : "bg-teal-900/30 border-teal-700/50 text-teal-300 hover:bg-teal-800/50 hover:text-teal-200 shadow-[0_0_10px_rgba(20,184,166,0.1)]"
              )}
              title="Click to view source"
            >
              📄 {citationEmoji(citation.doc_name)} {citation.doc_name} (p. {citation.page})
            </button>
          );
        }
      }
      i++;
    }

    return result;
  };

  /**
   * Recursively walks the markdown AST and splits string nodes on
   * `[doc, p. N]`. Recursing into inline formatting (strong, em, del,
   * etc.) means citations wrapped in **bold** or *italic* are still
   * converted to buttons — previously they rendered as plain text
   * because only top-level string children were scanned.
   */
  const processChildren = (children: ReactNode): ReactNode => {
    return React.Children.map(children, (child) => {
      if (typeof child === "string") {
        return processText(child);
      }
      if (React.isValidElement(child)) {
        const el = child as ReactElement<{ children?: ReactNode }>;
        const type = el.type;
        if (typeof type === "string" && SKIP_RECURSION.has(type)) {
          return child;
        }
        if (el.props.children === undefined) {
          return child;
        }
        return React.cloneElement(el, {
          children: processChildren(el.props.children),
        });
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
            <div className="max-w-none break-words">
              <ReactMarkdown
                remarkPlugins={[remarkGfm, remarkBreaks]}
                components={{
                  p: ({ children }) => (
                    <p className="mb-3 leading-relaxed">{processChildren(children)}</p>
                  ),
                  ul: ({ children }) => (
                    <ul className="list-disc list-outside space-y-1 my-3 ml-4">{children}</ul>
                  ),
                  ol: ({ children }) => (
                    <ol className="list-decimal list-outside space-y-1 my-3 ml-4">{children}</ol>
                  ),
                  li: ({ children }) => (
                    <li className="pl-1">{processChildren(children)}</li>
                  ),
                  table: ({ children }) => (
                    <div className="overflow-x-auto my-4 rounded-lg border border-white/20">
                      <table className="w-full text-sm text-left border-collapse">
                        {children}
                      </table>
                    </div>
                  ),
                  thead: ({ children }) => (
                    <thead className="bg-white/10 text-slate-200">{children}</thead>
                  ),
                  tbody: ({ children }) => (
                    <tbody className="divide-y divide-white/10">{children}</tbody>
                  ),
                  tr: ({ children }) => (
                    <tr className="hover:bg-white/5 transition-colors">{children}</tr>
                  ),
                  th: ({ children }) => (
                    <th className="px-4 py-3 font-semibold border-b border-white/20">
                      {processChildren(children)}
                    </th>
                  ),
                  td: ({ children }) => (
                    <td className="px-4 py-3 border-b border-white/10">
                      {processChildren(children)}
                    </td>
                  ),
                  h1: ({ children }) => <h1 className="text-xl font-bold mt-4 mb-2">{children}</h1>,
                  h2: ({ children }) => <h2 className="text-lg font-bold mt-4 mb-2">{children}</h2>,
                  h3: ({ children }) => <h3 className="text-md font-bold mt-3 mb-2">{children}</h3>,
                  code: ({ children }) => (
                    <code className="bg-slate-800 text-teal-300 px-1.5 py-0.5 rounded text-sm font-mono">
                      {children}
                    </code>
                  ),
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