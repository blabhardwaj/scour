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

export function useAnswer() {
  const refresh = useRefreshRuns();
  return useMutation({
    mutationFn: ({ runId, body }: { runId: string; body: Schemas["AnswersIn"] }) =>
      api<{ id: string; status: string }>(`/api/v1/runs/${runId}/answers`, { method: "POST", body }),
    onSuccess: refresh,
  });
}
