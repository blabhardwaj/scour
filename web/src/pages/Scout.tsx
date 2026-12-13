import { useEffect } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { Download, RotateCw, Square, Columns2 } from "lucide-react";
import { useCancelRun, useRun, useRunAgainWith, useRunEvents, useSchedule, useScout } from "@/api/hooks";
import { NeedsYou } from "@/components/NeedsYou";
import { StatusDot } from "@/components/StatusDot";
import { Answers } from "@/components/run/Answers";
import { Evidence } from "@/components/run/Evidence";
import { History } from "@/components/run/History";
import { Console, RunStats, seconds, useNow } from "@/components/run/Live";
import { Trace } from "@/components/run/Trace";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/format";
import { BUTTON, SECONDARY } from "@/lib/ui";

const LIVE = new Set(["queued", "running"]);
const ACTIVE = new Set(["queued", "running", "needs_input"]);
const TABS = [["answers", "Answers"], ["evidence", "Evidence"], ["history", "History"], ["trace", "Trace"]] as const;
type Tab = (typeof TABS)[number][0];

function WeeklySwitch({ scoutId, weekly, last, archived }: { scoutId: string; weekly: boolean; last: string | null; archived: boolean }) {
  const schedule = useSchedule(scoutId);
  const next = last ? new Date(Math.max(Date.now(), new Date(last).getTime() + 7 * 86_400_000)) : null;
  return (
    <label className="mt-2 inline-flex items-center gap-2 text-muted">
      <input type="checkbox" role="switch" checked={weekly} disabled={schedule.isPending || archived}
             onChange={(event) => schedule.mutate(event.target.checked ? "weekly" : null)}
             className="size-4 accent-navy" />
      <span>Run weekly{weekly && next ? `, next about ${next.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}` : ""}</span>
      {schedule.error && <span role="alert" className="text-red">{schedule.error.message}</span>}
    </label>
  );
}

export function Scout() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const scout = useScout(id);
  const runs = scout.data?.runs ?? [];
  const chosen = runs.find((run) => run.id === params.get("run")) ?? runs[0];
  const run = useRun(chosen?.id);
  const events = useRunEvents(chosen?.id, chosen?.status);
  const status = events.status ?? chosen?.status ?? "";
  const cancel = useCancelRun();
  const again = useRunAgainWith(id);
  const now = useNow(LIVE.has(status));
  useEffect(() => { void run.refetch(); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps

  function set(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) next.delete(key);
      else next.set(key, value);
    }
    setParams(next, { replace: true });
  }

  if (scout.error) return <p role="alert" className="text-red">{scout.error.message}</p>;
  if (!scout.data) return <p className="text-muted">Loading…</p>;
  const detail = run.data?.id === chosen?.id ? run.data : undefined;
  const started = detail?.started ?? chosen?.started;
  const finished = detail?.finished ?? chosen?.finished;
  const elapsed = seconds(started, finished && !LIVE.has(status) ? new Date(finished).getTime() : now);
  const pause = status === "needs_input" && detail?.pause && chosen
    ? { run: chosen, scout: scout.data, pause: detail.pause } : null;
  const live = ACTIVE.has(status);
  const fallback: Tab = status === "done" ? "answers" : "trace";
  const tab = (TABS.some(([key]) => key === params.get("tab")) ? params.get("tab") : fallback) as Tab;
  const funnel = detail?.funnel;

  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-5">
      <nav aria-label="Breadcrumb" className="text-muted"><Link to="/" className="text-muted">Roles</Link> / {scout.data.role}</nav>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="m-0 text-[22px] font-semibold tracking-tight">
            {scout.data.role} <span className="font-normal text-muted">in {scout.data.location_label}</span>
          </h1>
          {chosen ? (
            <p className="m-0 mt-0.5 flex flex-wrap items-center gap-x-2 text-muted">
              <span>Run {chosen.number} of {runs.length}</span>·<StatusDot status={status} />
              {finished && !live ? <>· <span>finished {relativeTime(finished, now).toLowerCase()}</span></>
                : started && <>· <span>started {relativeTime(started, now).toLowerCase()}</span></>}
              {funnel && funnel.length > 1 && <span>· {funnel[funnel.length - 2]?.count} kept from {funnel[0]?.count} ads checked</span>}
              {LIVE.has(status) && <span>· you can close this page, the run keeps going</span>}
            </p>
          ) : <p className="m-0 mt-0.5 text-muted">Not run yet.</p>}
          <WeeklySwitch scoutId={id} weekly={scout.data.schedule === "weekly"}
                        last={runs[0]?.created ?? null} archived={scout.data.archived} />
        </div>
        <div className="flex flex-wrap gap-2">
          {runs.length > 1 && (
            <select aria-label="Choose a run" value={chosen?.id} className="h-9 rounded-lg border border-line bg-white px-2.5"
                    onChange={(event) => set({ run: event.target.value, claim: null, lens: null })}>
              {runs.map((item) => <option key={item.id} value={item.id}>Run {item.number}</option>)}
            </select>
          )}
          {chosen && status === "done" && (
            <>
              <a className={SECONDARY} href={`/api/v1/runs/${chosen.id}/brief.md`}><Download size={13} aria-hidden="true" />Markdown</a>
              <a className={SECONDARY} href={`/api/v1/runs/${chosen.id}/brief.json`}><Download size={13} aria-hidden="true" />JSON</a>
              <Link className={SECONDARY} to={`/compare?a=${chosen.id}`}><Columns2 size={13} aria-hidden="true" />Compare</Link>
            </>
          )}
          {chosen && live && (
            <button type="button" className={SECONDARY} disabled={cancel.isPending}
                    onClick={() => cancel.mutate(chosen.id)}><Square size={13} aria-hidden="true" /> Stop</button>
          )}
          {!live && (
            <button type="button" className={BUTTON} disabled={again.isPending}
                    onClick={() => again.mutate({}, { onSuccess: () => set({ run: null, tab: null, claim: null }) })}>
              <RotateCw size={13} aria-hidden="true" className="mr-1.5" /> Run again
            </button>
          )}
        </div>
      </header>
      {(cancel.error || again.error) && <p role="alert" className="m-0 text-red">{(cancel.error ?? again.error)?.message}</p>}
      {status === "failed" && detail?.error_message && (
        <p role="alert" className="m-0 rounded-lg bg-red-tint px-3 py-2 text-red">The run failed: {detail.error_message}</p>
      )}
      {pause && <NeedsYou key={pause.pause.id} item={pause} onAnswered={events.reopen} />}
      {live ? (
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
          <Console steps={events.steps} live={LIVE.has(status)} />
          <RunStats steps={events.steps} elapsed={elapsed} />
        </div>
      ) : chosen && (
        <>
          <div role="tablist" aria-label="Run views" className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-hairline">
            {TABS.map(([key, name]) => (
              <button key={key} role="tab" type="button" aria-selected={tab === key}
                      onClick={() => set({ tab: key === fallback ? null : key })}
                      className={cn("-mb-px shrink-0 border-b-2 px-3 py-2 font-medium",
                        tab === key ? "border-navy text-navy" : "border-transparent text-muted hover:text-ink")}>
                {name}
              </button>
            ))}
          </div>
          <div role="tabpanel">
            {tab === "answers" && (detail ? <Answers scoutId={id} run={detail} selected={params.get("claim")}
                                                     drawer={params.get("lens") === "1"}
                                                     onSelect={(key) => set({ claim: key, lens: null })}
                                                     onOpen={(key) => set({ claim: key, lens: "1" })}
                                                     onClose={() => set({ lens: null })}
                                                     onTrace={() => set({ tab: "trace", lens: null })}
                                                     onPickRun={(runId) => set({ run: runId, claim: null, lens: null })} />
              : <p className="text-muted">Loading…</p>)}
            {tab === "evidence" && <Evidence runId={chosen.id} />}
            {tab === "history" && <History scout={scout.data} selected={chosen.id}
                                           onSelect={(runId) => set({ run: runId, tab: null, claim: null })} />}
            {tab === "trace" && (
              <>
                <p className="m-0 mb-3"><Link to={`/runs/${chosen.id}`}>Open the trace on its own page</Link></p>
                <Trace runId={chosen.id} steps={events.steps} funnel={funnel ?? null} />
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}
