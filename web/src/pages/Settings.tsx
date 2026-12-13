import { LogOut } from "lucide-react";
import { useNavigate } from "react-router";
import { useMe, useSignOut, useUpdateMe } from "@/api/hooks";

export function Settings() {
  const me = useMe();
  const update = useUpdateMe();
  const signOut = useSignOut();
  const navigate = useNavigate();
  if (!me.data) return null;
  const approval = me.data.require_plan_approval;
  return (
    <div className="mx-auto flex max-w-[720px] flex-col gap-8">
      <h1 className="m-0 text-2xl font-semibold">Settings</h1>
      <section className="flex flex-col items-start gap-3" aria-labelledby="runs-heading">
        <h2 id="runs-heading" className="section-label">Runs</h2>
        <div className="flex w-full items-start justify-between gap-6 rounded-xl border border-hairline p-4">
          <div>
            <p className="m-0 font-medium" id="approval-label">Review each plan before it runs</p>
            <p className="m-0 text-muted">
              {approval
                ? "Runs pause after the agent drafts its titles and window, and wait in your inbox."
                : "Runs start searching straight away. The plan is still recorded in the trace."}
            </p>
          </div>
          <button type="button" role="switch" aria-checked={approval} aria-labelledby="approval-label"
                  disabled={update.isPending}
                  onClick={() => update.mutate({ require_plan_approval: !approval })}
                  className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${approval ? "bg-navy" : "bg-track"}`}>
            <span className={`absolute top-0.5 size-5 rounded-full bg-white transition-all ${approval ? "left-[22px]" : "left-0.5"}`} />
            <span className="sr-only">{approval ? "On" : "Off"}</span>
          </button>
        </div>
        {update.error && <p role="alert" className="m-0 rounded-lg bg-red-tint px-3 py-2 text-red">{update.error.message}</p>}
      </section>
      <section className="flex flex-col items-start gap-3" aria-labelledby="account-heading">
        <h2 id="account-heading" className="section-label">Account</h2>
        <dl className="m-0 grid w-full grid-cols-[64px_1fr] sm:grid-cols-[120px_1fr] gap-y-2 rounded-xl border border-hairline p-4">
          <dt className="text-muted">Name</dt><dd className="m-0">{me.data.name}</dd>
          <dt className="text-muted">Email</dt><dd className="m-0 break-all">{me.data.email}</dd>
        </dl>
        <button type="button" disabled={signOut.isPending}
                onClick={() => signOut.mutate(undefined, { onSuccess: () => navigate("/sign-in", { replace: true }) })}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line px-3 font-medium hover:bg-hover">
          <LogOut size={14} aria-hidden="true" /> Sign out
        </button>
      </section>
    </div>
  );
}
