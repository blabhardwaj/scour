import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate } from "react-router";
import { api } from "@/api/client";
import { useMe } from "@/api/hooks";
import { Logo } from "@/components/Logo";

export function SignIn() {
  const me = useMe();
  const queries = useQueryClient();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const submit = useMutation({
    mutationFn: () => api(`/api/v1/auth/${mode}`, {
      method: "POST",
      body: mode === "login" ? { email: form.email, password: form.password } : form,
    }),
    onSuccess: () => queries.invalidateQueries({ queryKey: ["me"] }),
  });
  if (me.data) return <Navigate to="/" replace />;
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    submit.mutate();
  };
  const field = "h-9 w-full rounded-lg border border-line px-3 outline-none focus:border-navy";
  return (
    <main className="grid min-h-full place-items-center bg-white px-4">
      <form onSubmit={onSubmit} className="flex w-full max-w-[360px] flex-col gap-4">
        <div className="flex items-center gap-2 text-lg font-semibold"><Logo /> scour.</div>
        <h1 className="m-0 text-2xl font-semibold">{mode === "login" ? "Sign in" : "Create an account"}</h1>
        {mode === "register" && (
          <label className="flex flex-col gap-1"><span className="text-muted">Name</span>
            <input className={field} required autoComplete="name" value={form.name}
                   onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
        )}
        <label className="flex flex-col gap-1"><span className="text-muted">Email</span>
          <input className={field} type="email" required autoComplete="email" value={form.email}
                 onChange={(event) => setForm({ ...form, email: event.target.value })} /></label>
        <label className="flex flex-col gap-1"><span className="text-muted">Password</span>
          <input className={field} type="password" required minLength={mode === "register" ? 12 : 1}
                 autoComplete={mode === "login" ? "current-password" : "new-password"} value={form.password}
                 onChange={(event) => setForm({ ...form, password: event.target.value })} /></label>
        {submit.error && <p role="alert" className="m-0 rounded-lg bg-red-tint px-3 py-2 text-red">{submit.error.message}</p>}
        <button type="submit" disabled={submit.isPending}
                className="h-9 w-full rounded-lg bg-navy font-medium text-white disabled:opacity-60">
          {mode === "login" ? "Sign in" : "Create account"}
        </button>
        <button type="button" className="w-full text-navy underline-offset-2 hover:underline"
                onClick={() => { setMode(mode === "login" ? "register" : "login"); submit.reset(); }}>
          {mode === "login" ? "New here? Create an account" : "Have an account? Sign in"}
        </button>
      </form>
    </main>
  );
}
