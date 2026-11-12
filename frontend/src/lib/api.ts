const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const API_KEY = process.env.NEXT_PUBLIC_API_KEY || "";

export type Document = {
  id: string;
  name: string;
  status: "queued" | "parsing" | "embedding" | "indexed" | "failed";
  page_count: number;
  error_message: string | null;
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
  conversation_id?: string;
};

export type HealthStatus = "ok" | "degraded" | "down";

export type HealthResponse = {
  status: HealthStatus;
  dependencies: Record<string, string>;
};

/**
 * SSE event union — matches every event the backend can emit.
 * Kept as a discriminated union so consumers get type-safe access to `data`.
 */
export type SSEEvent =
  | { event: "state"; data: { state: string } }
  | { event: "token"; data: { token: string } }
  | { event: "feedback"; data: { loop: number; message: string } }
  | { event: "correction"; data: { answer: string } }
  | {
      event: "metadata";
      data: {
        conversation_id?: string;
        citations: Citation[];
        tools_used: string[];
        evidence_count: number;
      };
    }
  | { event: "error"; data: { message: string; recoverable?: boolean } };

function authHeaders(): Record<string, string> {
  return API_KEY ? { "X-API-Key": API_KEY } : {};
}

async function readError(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (body && typeof body.message === "string") return body.message;
  } catch {
    /* fall through */
  }
  return fallback;
}

export const api = {
  getDocuments: async (): Promise<{ items: Document[] }> => {
    const res = await fetch(`${API_URL}/documents`, {
      headers: authHeaders(),
    });
    if (!res.ok) throw new Error("Failed to fetch documents");
    return res.json();
  },

  uploadDocument: async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_URL}/documents`, {
      method: "POST",
      headers: authHeaders(),
      body: formData,
    });
    if (!res.ok) {
      throw new Error(await readError(res, "Upload failed"));
    }
    return res.json();
  },

  deleteDocument: async (id: string) => {
    const res = await fetch(`${API_URL}/documents/${id}`, {
      method: "DELETE",
      headers: authHeaders(),
    });
    if (!res.ok) {
      throw new Error(await readError(res, "Delete failed"));
    }
    return res.json();
  },

  getHealth: async (): Promise<HealthResponse> => {
    const res = await fetch(`${API_URL}/health`);
    // /health returns 503 when degraded — body is still valid JSON.
    if (res.status === 503) {
      return res.json();
    }
    if (!res.ok) throw new Error("Health check failed");
    return res.json();
  },

  /**
   * Stream a chat response from the backend.
   *
   * @param message       User's message
   * @param conversationId Optional backend conversation ID. Send this on
   *                       every turn after the first so the QueryRewriter
   *                       can resolve pronouns ("its", "that") from history.
   */
  chatStream: async function* (
    message: string,
    conversationId?: string | null
  ): AsyncGenerator<SSEEvent, void, unknown> {
    const body: { message: string; conversation_id?: string } = { message };
    if (conversationId) body.conversation_id = conversationId;

    const res = await fetch(`${API_URL}/chat/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        ...authHeaders(),
      },
      body: JSON.stringify(body),
    });

    if (!res.ok) {
      throw new Error(await readError(res, "Chat failed"));
    }
    if (!res.body) throw new Error("No response body");

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";

      for (const part of parts) {
        if (!part.trim()) continue;

        const eventMatch = part.match(/^event: (.*)$/m);
        const dataMatch = part.match(/^data: (.*)$/m);

        if (eventMatch && dataMatch) {
          try {
            yield {
              event: eventMatch[1].trim(),
              data: JSON.parse(dataMatch[1]),
            } as SSEEvent;
          } catch (e) {
            console.error("Failed to parse SSE data:", e, part);
          }
        }
      }
    }
  },
};