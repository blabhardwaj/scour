import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "./client";

export type Me = { id: string; name: string; email: string; require_plan_approval: boolean };

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/api/v1/me"),
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
  });
}
