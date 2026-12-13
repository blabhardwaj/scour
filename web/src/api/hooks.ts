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
