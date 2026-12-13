import { Link, useSearchParams } from "react-router";
import { useRuns, type RunItem } from "@/api/hooks";
import { StatusDot } from "@/components/StatusDot";
import { duration, payBand, relativeTime } from "@/lib/format";
import { cn } from "@/lib/cn";
import { SECONDARY } from "@/lib/ui";

const FILTERS = [["", "All"], ["running", "Running"], ["needs_input", "Waiting on you"], ["done", "Done"],
  ["failed", "Failed"], ["cancelled", "Stopped"]] as const;

const TRIGGERS: Record<string, string> = { user: "You", suggestion: "Next move", schedule: "Schedule", migration: "Imported" };

function spend(run: RunItem) {
  const tokens = run.tokens >= 1000 ? `${(run.tokens / 1000).toFixed(1)}k` : String(run.tokens);
  return `${tokens} tokens · ${run.web_searches} web ${run.web_searches === 1 ? "search" : "searches"}`;
}

function result(run: RunItem) {
  const summary = run.summary;
  if (run.status === "failed") return run.error_message ?? "Failed";
  if (summary.ads == null) return "—";
  return [`${summary.ads} ads`, summary.outlook, summary.pay_band && payBand(summary.pay_band)].filter(Boolean).join(" · ");
}

function Card({ run }: { run: RunItem }) {
  return (
    <li className="flex flex-col gap-1 border-b border-hairline py-3">
      <Link to={`/scouts/${run.scout_id}?run=${run.id}`} className="font-medium">{run.role} · {run.location_label}</Link>
      <span className="flex flex-wrap items-center gap-x-2 text-xs text-muted">
        <StatusDot status={run.status} /> Run {run.number} · {relativeTime(run.created)}
      </span>
      <span className={cn(run.status === "failed" && "text-red")}>{result(run)}</span>
      <span className="text-xs text-muted">{spend(run)} · <Link to={`/runs/${run.id}`}>Trace</Link></span>
    </li>
  );
}

export function Runs() {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const runs = useRuns(status);
  const items = runs.data ?? [];
  return (
    <div className="mx-auto flex max-w-[1124px] flex-col gap-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="m-0 text-[22px] font-semibold tracking-tight">Runs</h1>
          <p className="m-0 mt-0.5 text-muted">Every run across your roles, newest first, with what it found and what it cost.</p>
        </div>
        <Link to="/compare" className={SECONDARY}>Compare two runs</Link>
      </header>
      <div role="group" aria-label="Filter by status" className="flex flex-wrap gap-1.5">
        {FILTERS.map(([value, label]) => (
          <button key={value} type="button" aria-pressed={status === value}
                  onClick={() => setParams(value ? { status: value } : {})}
                  className={cn("h-8 rounded-full border px-3 text-xs font-medium",
                    status === value ? "border-navy bg-navy text-white" : "border-line bg-white hover:bg-hover")}>
            {label}
          </button>
        ))}
      </div>
      {runs.error && <p role="alert" className="text-red">{runs.error.message}</p>}
      {runs.isPending ? <p className="text-muted">Loading…</p> : items.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line p-6 text-center text-muted">
          {status ? "No runs with this status." : "No runs yet. Start one from Roles."}
        </p>
      ) : (
        <>
          <ul className="m-0 list-none p-0 sm:hidden">{items.map((run) => <Card key={run.id} run={run} />)}</ul>
          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[640px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                  {["Role", "Run", "Status", "Result", "Spend", "Started"].map((name) =>
                    <th key={name} scope="col" className={cn("px-3 py-2 font-semibold", name === "Spend" && "hidden lg:table-cell")}>{name}</th>)}
                </tr>
              </thead>
              <tbody>
                {items.map((run) => (
                  <tr key={run.id} className="border-b border-hairline align-top">
                    <td className="px-3 py-3">
                      <Link to={`/scouts/${run.scout_id}?run=${run.id}`} className="font-medium">{run.role}</Link>
                      <span className="block text-xs text-muted">{run.location_label}</span>
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      {run.number} <span className="text-xs text-muted">· {TRIGGERS[run.trigger] ?? run.trigger}</span>
                    </td>
                    <td className="px-3 py-3"><StatusDot status={run.status} /></td>
                    <td className={cn("px-3 py-3", run.status === "failed" && "text-red")}>{result(run)}</td>
                    <td className="hidden px-3 py-3 text-xs text-muted lg:table-cell">
                      {spend(run)}<span className="block"><Link to={`/runs/${run.id}`}>{run.steps} steps in the trace</Link></span>
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      {relativeTime(run.created)}
                      {duration(run.started, run.finished) && <span className="block text-xs text-muted">took {duration(run.started, run.finished)}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
