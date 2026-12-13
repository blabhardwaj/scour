import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { Download, RotateCw, Square } from "lucide-react";
import { useCancelRun, useRun, useRunAgain, useRunEvents, useScout, type Step } from "@/api/hooks";
import { ConfidenceSignal } from "@/components/ConfidenceSignal";
import { NeedsYou } from "@/components/NeedsYou";
import { StatusDot } from "@/components/StatusDot";
import { cn } from "@/lib/cn";
import { payBand, relativeTime } from "@/lib/format";
import { SECONDARY } from "@/lib/ui";

const LIVE = new Set(["queued", "running"]);
const ACTIVE = new Set(["queued", "running", "needs_input"]);

function useNow(ticking: boolean) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!ticking) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [ticking]);
  return now;
}

function seconds(from: string | null | undefined, to: number) {
  return from ? Math.max(0, (to - new Date(from).getTime()) / 1000) : 0;
}

function dotColour(step: Step) {
  if (step.status === "rejected" || step.status === "error") return "bg-red";
  if (step.actor === "model") return "bg-navy";
  if (step.actor === "user") return "bg-sky-text";
  return "bg-sky";
}

function Console({ steps, live }: { steps: Step[]; live: boolean }) {
  const first = steps[0]?.started;
  return (
    <section aria-labelledby="console" className="min-w-0">
      <h2 id="console" className="section-label mb-3">Agent console</h2>
      {steps.length === 0 && <p className="text-muted">{live ? "Waiting for the first step…" : "No steps recorded."}</p>}
      <ol className="m-0 list-none p-0" aria-live="polite">
        {steps.map((step, index) => (
          <li key={step.seq} className="grid grid-cols-[44px_14px_1fr] gap-x-3 pb-4">
            <span className="num pt-0.5 text-right text-xs text-muted">
              {seconds(first, new Date(step.started ?? first ?? 0).getTime()).toFixed(1)} s
            </span>
            <span className="relative flex justify-center">
              <span className={cn("mt-1.5 size-2.5 rounded-full", dotColour(step),
                live && index === steps.length - 1 && "ring-4 ring-sky-tint")} aria-hidden="true" />
              {index < steps.length - 1 && <span className="absolute top-5 -bottom-4 w-px bg-hairline" aria-hidden="true" />}
            </span>
            <span className="min-w-0">
              <span className="block font-medium">
                {(step.status === "rejected" || step.status === "error") && <span className="sr-only">Blocked: </span>}
                {step.title}
              </span>
              {step.reason && !step.title.includes(step.reason) && <span className="block text-muted">{step.reason}</span>}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

type Round = { relevant?: number; minimum?: number; target?: number };
type Funnel = { stage: string; count: number }[];

function latest<T>(steps: Step[], kind: string, key?: string): T | undefined {
  const found = [...steps].reverse().find((step) => step.kind === kind);
  const output = found?.output as Record<string, unknown> | undefined;
  return (key ? output?.[key] : output) as T | undefined;
}

function Sieve({ steps, elapsed }: { steps: Step[]; elapsed: number }) {
  const round = latest<Round>(steps, "round.checked");
  const funnel = latest<Funnel>(steps, "filter.applied", "funnel");
  const kept = round?.relevant ?? 0;
  const wanted = round?.minimum ?? 0;
  const tokens = steps.reduce((sum, step) => sum + (step.tokens_in ?? 0) + (step.tokens_out ?? 0), 0);
  const web = steps.reduce((sum, step) => sum + (step.web_searches ?? 0), 0);
  const called = steps.filter((step) => step.kind === "tool.called").length;
  const blocked = steps.filter((step) => step.kind === "tool.rejected").length;
  const top = funnel?.[0]?.count || 1;
  return (
    <aside className="flex flex-col gap-5 self-start rounded-xl border border-hairline p-4">
      <div>
        <h2 className="section-label">Ads kept so far</h2>
        {round ? (
          <>
            <p className="m-0 mt-2"><span className="num text-2xl font-semibold">{kept}</span>
              <span className="text-muted"> of {wanted} wanted</span></p>
            <div className="mt-2 h-1 rounded-full bg-hairline" role="progressbar" aria-valuemin={0}
                 aria-valuemax={wanted} aria-valuenow={Math.min(kept, wanted)} aria-label="Ads kept against the minimum">
              <div className="h-1 rounded-full bg-navy" style={{ width: `${Math.min(100, (100 * kept) / (wanted || 1))}%` }} />
            </div>
          </>
        ) : <p className="m-0 mt-2 text-muted">Counted after the first search round.</p>}
      </div>
      {funnel && (
        <div>
          <h2 className="section-label mb-2">Sieve</h2>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
            {funnel.map(({ stage, count }, index) => (
              <li key={stage} className="grid grid-cols-[1fr_1.4fr] items-center gap-3 text-xs">
                <span><span className="num">{count}</span> {stage}</span>
                <span className="h-1 rounded-full bg-hairline">
                  <span className={cn("block h-1 rounded-full", index === funnel.length - 1 ? "bg-sky" : "bg-navy")}
                        style={{ width: `${(100 * count) / top}%` }} />
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-hairline pt-4">
        <div><dt className="text-xs text-muted">Web searches</dt><dd className="num m-0 font-medium">{web}</dd></div>
        <div><dt className="text-xs text-muted">Model tokens</dt><dd className="num m-0 font-medium">{tokens.toLocaleString("en-IN")}</dd></div>
        <div><dt className="text-xs text-muted">Tool calls</dt>
          <dd className="num m-0 font-medium">{called}{blocked ? ` · ${blocked} blocked` : ""}</dd></div>
        <div><dt className="text-xs text-muted">Elapsed</dt><dd className="num m-0 font-medium">{Math.round(elapsed)} s</dd></div>
      </dl>
    </aside>
  );
}

export function Scout() {
  const { id = "" } = useParams();
  const scout = useScout(id);
  const latestRun = scout.data?.runs[0];
  const run = useRun(latestRun?.id);
  const events = useRunEvents(latestRun?.id, latestRun?.status);
  const status = events.status ?? latestRun?.status ?? "";
  const cancel = useCancelRun();
  const again = useRunAgain();
  const now = useNow(LIVE.has(status));
  useEffect(() => { void run.refetch(); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps

  if (scout.error) return <p role="alert" className="text-red">{scout.error.message}</p>;
  if (!scout.data) return <p className="text-muted">Loading…</p>;
  const detail = run.data;
  const summary = latestRun?.summary;
  const started = detail?.started ?? latestRun?.started;
  const finished = detail?.finished;
  const elapsed = seconds(started, finished && !LIVE.has(status) ? new Date(finished).getTime() : now);
  const pause = status === "needs_input" && detail?.pause && latestRun
    ? { run: latestRun, scout: scout.data, pause: detail.pause } : null;

  return (
    <div className="mx-auto flex max-w-[1124px] flex-col gap-6">
      <nav aria-label="Breadcrumb" className="text-muted"><Link to="/" className="text-muted">Roles</Link> / {scout.data.role}</nav>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="m-0 text-[22px] font-semibold tracking-tight">
            {scout.data.role} <span className="font-normal text-muted">in {scout.data.location_label}</span>
          </h1>
          {latestRun ? (
            <p className="m-0 mt-0.5 flex flex-wrap items-center gap-x-2 text-muted">
              <span>Run {latestRun.number}</span>·<StatusDot status={status} />
              {finished && !ACTIVE.has(status) ? <>· <span>finished {relativeTime(finished, now).toLowerCase()}</span></>
                : started && <>· <span>started {relativeTime(started, now).toLowerCase()}</span></>}
              {LIVE.has(status) && <span>· you can close this page, the run keeps going</span>}
            </p>
          ) : <p className="m-0 mt-0.5 text-muted">Not run yet.</p>}
        </div>
        <div className="flex gap-2">
          {latestRun && ACTIVE.has(status) && (
            <button type="button" className={SECONDARY} disabled={cancel.isPending}
                    onClick={() => cancel.mutate(latestRun.id)}><Square size={13} aria-hidden="true" /> Stop</button>
          )}
          {!ACTIVE.has(status) && (
            <button type="button" className={SECONDARY} disabled={again.isPending}
                    onClick={() => again.mutate(scout.data.id)}><RotateCw size={13} aria-hidden="true" /> Run again</button>
          )}
        </div>
      </header>
      {(cancel.error || again.error) && <p role="alert" className="m-0 text-red">{(cancel.error ?? again.error)?.message}</p>}
      {status === "failed" && detail?.error_message && (
        <p role="alert" className="m-0 rounded-lg bg-red-tint px-3 py-2 text-red">The run failed: {detail.error_message}</p>
      )}
      {pause && <NeedsYou key={pause.pause.id} item={pause} onAnswered={events.reopen} />}
      {status === "done" && summary && latestRun && (
        <section aria-label="Result" className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl bg-sky-tint px-4 py-3">
          {summary.outlook && <span className="inline-flex items-center gap-2"><strong>{summary.outlook}</strong>
            {summary.outlook_confidence && <ConfidenceSignal level={summary.outlook_confidence} />}</span>}
          <span><span className="num font-semibold">{summary.ads ?? 0}</span> ads</span>
          <span>{summary.pay_band ? payBand(summary.pay_band) : `Too few published pay (${summary.pay_reported ?? 0})`}</span>
          <span className="ml-auto flex gap-3">
            <a href={`/api/v1/runs/${latestRun.id}/brief.md`} className="inline-flex items-center gap-1"><Download size={13} aria-hidden="true" />Markdown</a>
            <a href={`/api/v1/runs/${latestRun.id}/brief.json`} className="inline-flex items-center gap-1"><Download size={13} aria-hidden="true" />JSON</a>
          </span>
        </section>
      )}
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Console steps={events.steps} live={LIVE.has(status)} />
        <Sieve steps={events.steps} elapsed={elapsed} />
      </div>
    </div>
  );
}
