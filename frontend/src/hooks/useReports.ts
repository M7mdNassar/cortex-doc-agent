"use client";

import { useCallback, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, Report, ReportSSEEvent } from "@/lib/api";

export function useReports() {
  return useQuery({
    queryKey: ["reports"],
    queryFn: api.getReports,
    refetchInterval: (query) => {
      const reports = query.state.data ?? [];
      const isProcessing = reports.some((r) =>
        ["pending", "planning", "researching", "designing", "rendering"].includes(
          r.status
        )
      );
      return isProcessing ? 3000 : false;
    },
  });
}

export type ReportGenerationState = {
  reportId: string | null;
  stage: string;
  plan: { title: string; level: number }[] | null;
  design: { template: string; colors: Record<string, string> } | null;
  ready: { page_count: number; size_bytes: number } | null;
  error: string | null;
};

const INITIAL_STATE: ReportGenerationState = {
  reportId: null,
  stage: "idle",
  plan: null,
  design: null,
  ready: null,
  error: null,
};

export function useGenerateReport() {
  const queryClient = useQueryClient();
  const [state, setState] = useState<ReportGenerationState>(INITIAL_STATE);
  const [isPending, setIsPending] = useState(false);

  const reset = useCallback(() => {
    setState(INITIAL_STATE);
    setIsPending(false);
  }, []);

  const generate = useCallback(
    async (payload: {
      request: string;
      title?: string | null;
      template_hint?: string | null;
    }) => {
      setIsPending(true);
      setState(INITIAL_STATE);

      const handle = (event: ReportSSEEvent) => {
        switch (event.event) {
          case "created":
            setState((prev) => ({
              ...prev,
              reportId: event.data.report_id,
              stage: "pending",
            }));
            break;
          case "stage":
            setState((prev) => ({ ...prev, stage: event.data.stage }));
            break;
          case "plan_ready":
            setState((prev) => ({ ...prev, plan: event.data.sections }));
            break;
          case "design_ready":
            setState((prev) => ({
              ...prev,
              design: {
                template: event.data.template,
                colors: event.data.colors,
              },
            }));
            break;
          case "pdf_ready":
            setState((prev) => ({
              ...prev,
              stage: "ready",
              ready: {
                page_count: event.data.page_count,
                size_bytes: event.data.size_bytes,
              },
            }));
            break;
          case "error":
            setState((prev) => ({ ...prev, error: event.data.message }));
            break;
        }
      };

      try {
        const stream = api.generateReportStream(payload);
        for await (const event of stream) handle(event);
      } catch (err) {
        setState((prev) => ({
          ...prev,
          error:
            err instanceof Error ? err.message : "Report generation failed.",
        }));
      } finally {
        setIsPending(false);
        queryClient.invalidateQueries({ queryKey: ["reports"] });
      }
    },
    [queryClient]
  );

  return { state, isPending, generate, reset };
}

/** Optional: fetch a single report for polling when not streaming. */
export function useReport(reportId: string | null) {
  return useQuery({
    queryKey: ["reports", reportId],
    queryFn: () => (reportId ? api.getReport(reportId) : Promise.resolve(null)),
    enabled: !!reportId,
    refetchInterval: (query) => {
      const report = query.state.data;
      if (!report) return false;
      const isProcessing = [
        "pending",
        "planning",
        "researching",
        "designing",
        "rendering",
      ].includes(report.status);
      return isProcessing ? 2000 : false;
    },
  });
}