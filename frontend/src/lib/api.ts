const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type Document = {
  id: string;
  name: string;
  status: "queued" | "parsing" | "embedding" | "indexed" | "failed";
};

export type Citation = {
  doc_id: string;
  doc_name: string;
  page: number;
  section: string | null;
  chunk_id: string;
  quote: string;
};

export type ChatResponse = {
  answer: string;
  state: string;
  loops: number;
  citations: Citation[];
  tools_used: string[];
  evidence_count: number;
};

export const api = {
  getDocuments: async (): Promise<{ items: Document[] }> => {
    const res = await fetch(`${API_URL}/documents`);
    if (!res.ok) throw new Error("Failed to fetch documents");
    return res.json();
  },

  uploadDocument: async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_URL}/documents`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const error = await res.json();
      throw new Error(error.message || "Upload failed");
    }
    return res.json();
  },

  deleteDocument: async (id: string) => {
    const res = await fetch(`${API_URL}/documents/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error("Delete failed");
    return res.json();
  },

  chatStream: async function* (message: string) {
    const res = await fetch(`${API_URL}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });

    if (!res.ok) throw new Error("Chat failed");
    if (!res.body) throw new Error("No response body");

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || ""; // Keep the last incomplete part

      for (const part of parts) {
        if (!part.trim()) continue;

        const eventMatch = part.match(/^event: (.*)$/m);
        const dataMatch = part.match(/^data: (.*)$/m);

        if (eventMatch && dataMatch) {
          yield {
            event: eventMatch[1],
            data: JSON.parse(dataMatch[1])
          };
        }
      }
    }
  }
};