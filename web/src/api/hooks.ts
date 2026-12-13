import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type Schemas } from "./client";

export type Me = Schemas["MeOut"];

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/api/v1/me"),
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
  });
}

export function useUpdateMe() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MeIn"]) => api<Me>("/api/v1/me", { method: "PATCH", body }),
    onSuccess: (me) => queries.setQueryData(["me"], me),
  });
}

export function useSignOut() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: () => api<Schemas["SignedOut"]>("/api/v1/auth/logout", { method: "POST" }),
    onSuccess: () => {
      queries.clear();
      queries.setQueryData(["me"], null);
    },
  });
}

export type ScoutItem = Schemas["ScoutListItem"];
export type InboxItem = Schemas["InboxItem"];
const ACTIVE = new Set(["queued", "running"]);

export function useScouts() {
  return useQuery({
    queryKey: ["scouts"],
    queryFn: () => api<ScoutItem[]>("/api/v1/scouts"),
    refetchInterval: (query) =>
      query.state.data?.some((item) => ACTIVE.has(item.latest_run?.status ?? "")) ? 3000 : false,
  });
}

export type RunItem = Schemas["RunListItem"];

export function useRuns(status: string) {
  return useQuery({
    queryKey: ["runs", status],
    queryFn: () => api<RunItem[]>(`/api/v1/runs?limit=100${status ? `&status=${status}` : ""}`),
    refetchInterval: (query) => query.state.data?.some((run) => ACTIVE.has(run.status)) ? 3000 : false,
  });
}

export function useInbox() {
  return useQuery({ queryKey: ["inbox"], queryFn: () => api<InboxItem[]>("/api/v1/inbox"), refetchInterval: 5000 });
}

export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: () => api<Schemas["HealthOut"]>("/api/v1/health/sources") });
}

export function usePlaces(text: string) {
  const q = text.trim();
  return useQuery({
    queryKey: ["places", q],
    queryFn: () => api<Schemas["PlaceOut"][]>(`/api/v1/places?q=${encodeURIComponent(q)}`),
    enabled: q.length >= 2,
    staleTime: 60_000,
  });
}

function useRefreshRuns() {
  const queries = useQueryClient();
  return () => Promise.all(["scouts", "inbox", "health"].map((key) => queries.invalidateQueries({ queryKey: [key] })));
}

export function useCreateScout() {
  const refresh = useRefreshRuns();
  return useMutation({
    mutationFn: (body: Schemas["ScoutIn"]) => api<Schemas["ScoutCreated"]>("/api/v1/scouts", { method: "POST", body }),
    onSuccess: refresh,
  });
}

export function useSchedule(scoutId: string) {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (schedule: "weekly" | null) =>
      api<Schemas["ScoutOut"]>(`/api/v1/scouts/${scoutId}`, { method: "PATCH", body: { schedule } }),
    onSuccess: () => Promise.all([["scout", scoutId], ["scouts"]].map((queryKey) => queries.invalidateQueries({ queryKey }))),
  });
}

export function useAnswer() {
  const refresh = useRefreshRuns();
  return useMutation({
    mutationFn: ({ runId, body }: { runId: string; body: Schemas["AnswersIn"] }) =>
      api<{ id: string; status: string }>(`/api/v1/runs/${runId}/answers`, { method: "POST", body }),
    onSuccess: refresh,
  });
}

export type ScoutDetail = Schemas["ScoutDetail"];
export type RunDetail = Schemas["RunDetail"];
export type Step = Schemas["StepOut"];

export function useScout(id: string) {
  return useQuery({ queryKey: ["scout", id], queryFn: () => api<ScoutDetail>(`/api/v1/scouts/${id}`), enabled: Boolean(id) });
}

export function useRun(id: string | undefined) {
  return useQuery({ queryKey: ["run", id], queryFn: () => api<RunDetail>(`/api/v1/runs/${id}`), enabled: Boolean(id) });
}

export type Comparison = Schemas["CompareOut"];

export function useCompare(a: string | null, b: string | null) {
  return useQuery({ queryKey: ["compare", a, b], enabled: Boolean(a && b && a !== b),
    queryFn: () => api<Comparison>(`/api/v1/runs/compare?a=${a}&b=${b}`) });
}

export function useCancelRun() {
  const refresh = useRefreshRuns();
  return useMutation({
    mutationFn: (runId: string) => api<{ id: string; status: string }>(`/api/v1/runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: refresh,
  });
}

export function useRunAgainWith(scoutId: string) {
  const refresh = useRefreshRuns();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["RunIn"] = {}) =>
      api<Schemas["RunOut"]>(`/api/v1/scouts/${scoutId}/runs`, { method: "POST", body }),
    onSuccess: () => Promise.all([refresh(), queries.invalidateQueries({ queryKey: ["scout", scoutId] })]),
  });
}

export function useRunEvents(runId: string | undefined, initialStatus: string | undefined) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [status, setStatus] = useState(initialStatus);
  const [generation, setGeneration] = useState(0);
  const queries = useQueryClient();
  useEffect(() => { setSteps([]); setStatus(initialStatus); }, [runId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!runId) return;
    const source = new EventSource(`/api/v1/runs/${runId}/events`);
    source.addEventListener("step", (event) => {
      const step = JSON.parse((event as MessageEvent<string>).data) as Step;
      setSteps((current) => current.some((item) => item.seq === step.seq) ? current
        : [...current, step].sort((a, b) => a.seq - b.seq));
    });
    source.addEventListener("run.status", (event) => {
      const data = JSON.parse((event as MessageEvent<string>).data) as { status: string };
      setStatus(data.status);
      source.close();
      void Promise.all(["run", "scout", "scouts", "inbox", "health"].map((key) =>
        queries.invalidateQueries({ queryKey: [key] })));
    });
    return () => source.close();
  }, [runId, generation, queries]);
  return { steps, status, reopen: () => { setStatus("queued"); setGeneration((n) => n + 1); } };
}

export type Posting = Schemas["PostingOut"];
export type PostingFilter = { fate?: string; source?: string; q?: string; offset?: number; limit?: number };

export function usePostings(runId: string | undefined, filter: PostingFilter) {
  const params = new URLSearchParams(Object.entries(filter).filter(([, value]) => value !== undefined && value !== "")
    .map(([key, value]) => [key, String(value)]));
  return useQuery({
    queryKey: ["postings", runId, params.toString()],
    queryFn: () => api<Schemas["PostingsPage"]>(`/api/v1/runs/${runId}/postings?${params}`),
    enabled: Boolean(runId),
    placeholderData: (previous) => previous,
  });
}
