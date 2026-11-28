const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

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

export type HealthStatus = "ok" | "degraded" | "down";

export type HealthResponse = {
  status: HealthStatus;
  dependencies: Record<string, string>;
};

export type VoiceTranscript = {
  text: string;
  language: string | null;
  duration_s: number;
  engine: string;
};

export type ReportStatus =
  | "pending"
  | "planning"
  | "researching"
  | "designing"
  | "rendering"
  | "ready"
  | "failed";

export type Report = {
  id: string;
  title: string;
  status: ReportStatus;
  template: string | null;
  page_count: number | null;
  size_bytes: number | null;
  error_message: string | null;
  created_at: string;
  download_url: string | null;
};

export type SSEEvent =
  | { event: "state"; data: { state: string } }
  | { event: "token"; data: { token: string } }
  | { event: "feedback"; data: { loop: number; message: string } }
  | { event: "correction"; data: { answer: string } }
  | { event: "transcript"; data: VoiceTranscript }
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

export type ReportSSEEvent =
  | { event: "created"; data: { report_id: string; status: string } }
  | { event: "stage"; data: { stage: "planning" | "researching" | "designing" | "rendering" } }
  | { event: "plan_ready"; data: { sections: { title: string; level: number }[] } }
  | { event: "design_ready"; data: { template: string; colors: Record<string, string> } }
  | {
      event: "pdf_ready";
      data: {
        report_id: string;
        page_count: number;
        size_bytes: number;
        template: string;
        download_url: string;
      };
    }
  | { event: "error"; data: { message: string; stage?: string } };

async function readError(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (body) {
      // Backend uses AppError → {code, message, ...}; FastAPI defaults use {detail}.
      if (typeof body.message === "string" && body.message) return body.message;
      if (typeof body.detail === "string" && body.detail) return body.detail;
    }
  } catch {
    /* fall through */
  }
  return fallback;
}

/**
 * Shared SSE frame parser. Yields one parsed event per `event: …\ndata: …\n\n`.
 * Both chat and reports emit this exact wire format.
 */
async function* parseSSE<T>(response: Response): AsyncGenerator<T, void, unknown> {
  if (!response.body) throw new Error("No response body");
  const reader = response.body.getReader();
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
          } as T;
        } catch (e) {
          console.error("Failed to parse SSE data:", e, part);
        }
      }
    }
  }
}

export const api = {
  getDocuments: async (): Promise<{ items: Document[] }> => {
    const res = await fetch(`${API_URL}/documents`);
    if (!res.ok) throw new Error(await readError(res, "Failed to fetch documents"));
    return res.json();
  },

  uploadDocument: async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_URL}/documents`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) throw new Error(await readError(res, "Upload failed"));
    return res.json();
  },

  deleteDocument: async (id: string) => {
    const res = await fetch(`${API_URL}/documents/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(await readError(res, "Delete failed"));
    return res.json();
  },

  deleteConversation: async (conversationId: string): Promise<void> => {
    const res = await fetch(`${API_URL}/conversations/${conversationId}`, {
      method: "DELETE",
    });
    if (!res.ok) throw new Error(await readError(res, "Delete conversation failed"));
  },

  getHealth: async (): Promise<HealthResponse> => {
    const res = await fetch(`${API_URL}/health`);
    if (res.status === 503) return res.json();
    if (!res.ok) throw new Error("Health check failed");
    return res.json();
  },

  // ── Voice (Phase 2) ────────────────────────────────────────────────

  voiceTranscribe: async (
    audio: Blob,
    filename = "recording.webm"
  ): Promise<VoiceTranscript> => {
    const form = new FormData();
    form.append("audio", audio, filename);
    const res = await fetch(`${API_URL}/voice/transcribe`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) throw new Error(await readError(res, "Transcription failed"));
    return res.json();
  },

  /** One-shot voice → streamed answer. Optional (default UI uses transcribe-then-chat). */
  voiceChatStream: async function* (
    audio: Blob,
    conversationId?: string | null,
    filename = "recording.webm"
  ): AsyncGenerator<SSEEvent, void, unknown> {
    const form = new FormData();
    form.append("audio", audio, filename);
    if (conversationId) form.append("conversation_id", conversationId);
    const res = await fetch(`${API_URL}/voice/chat`, { method: "POST", body: form });
    if (!res.ok) throw new Error(await readError(res, "Voice chat failed"));
    yield* parseSSE<SSEEvent>(res);
  },

  // ── Chat (existing) ────────────────────────────────────────────────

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
      },
      body: JSON.stringify(body),
    });

    if (!res.ok) throw new Error(await readError(res, "Chat failed"));
    yield* parseSSE<SSEEvent>(res);
  },

  // ── Reports (Phase 4) ──────────────────────────────────────────────

  getReports: async (): Promise<Report[]> => {
    const res = await fetch(`${API_URL}/reports`);
    if (!res.ok) throw new Error(await readError(res, "Failed to load reports"));
    return res.json();
  },

  getReport: async (id: string): Promise<Report> => {
    const res = await fetch(`${API_URL}/reports/${id}`);
    if (!res.ok) throw new Error(await readError(res, "Report not found"));
    return res.json();
  },

  reportDownloadUrl: (id: string): string => `${API_URL}/reports/${id}/download`,

  generateReportStream: async function* (payload: {
    request: string;
    title?: string | null;
    template_hint?: string | null;
  }): AsyncGenerator<ReportSSEEvent, void, unknown> {
    const res = await fetch(`${API_URL}/reports/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await readError(res, "Report generation failed"));
    yield* parseSSE<ReportSSEEvent>(res);
  },
};
