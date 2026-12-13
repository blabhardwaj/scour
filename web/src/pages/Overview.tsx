import { useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import { useAnswer, useCreateScout, useHealth, useInbox, useScouts, type InboxItem, type ScoutItem } from "@/api/hooks";
import { ConfidenceSignal } from "@/components/ConfidenceSignal";
import { PlacePicker, type Place } from "@/components/PlacePicker";
import { RibbonKey, RIBBON_LEGEND, RunRibbon } from "@/components/RunRibbon";
import { Sparkline } from "@/components/Sparkline";
import { StatusDot } from "@/components/StatusDot";
import { cn } from "@/lib/cn";
import { duration, payBand, relativeTime } from "@/lib/format";

const ACTIVE = new Set(["queued", "running"]);
const BUTTON = "inline-flex h-9 shrink-0 items-center rounded-lg bg-navy px-4 font-medium text-white hover:bg-navy-deep disabled:opacity-60";

function NewScout({ initialRole }: { initialRole: string }) {
  const [role, setRole] = useState(initialRole);
  const [place, setPlace] = useState<Place>({ label: "", id: null });
  const create = useCreateScout();
  const roleInput = useRef<HTMLInputElement>(null);
  return (
    <form id="new-scout" aria-label="Scout a new role"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate({ role: role.trim(), location_label: place.label.trim(), place_id: place.id, run: true },
              { onSuccess: () => { setRole(""); setPlace({ label: "", id: null }); roleInput.current?.focus(); } });
          }}
          className="flex flex-col gap-2 rounded-xl border border-hairline p-3 sm:flex-row sm:items-center">
      <input ref={roleInput} aria-label="Role" placeholder="Role, e.g. Data analyst" value={role} required
             autoFocus={Boolean(initialRole)} maxLength={80} onChange={(event) => setRole(event.target.value)}
             className="h-9 min-w-0 shrink-0 rounded-lg border border-line px-3 sm:flex-1 outline-none focus:border-sky-text" />
      <PlacePicker value={place} onChange={setPlace} className="min-w-0 sm:flex-1" />
      <button type="submit" className={BUTTON} disabled={create.isPending || !role.trim() || !place.label.trim()}>
        {create.isPending ? "Starting…" : "Run"}
      </button>
      {create.error && <p role="alert" className="m-0 text-red">{create.error.message}</p>}
    </form>
  );
}

function NeedsYou({ item }: { item: InboxItem }) {
  const pause = item.pause;
  const questions = pause?.questions ?? {};
  const [answers, setAnswers] = useState<Record<string, string>>(
    Object.fromEntries(Object.keys(questions).map((key) => [key, ""])));
  const [place, setPlace] = useState<Place>({ label: "", id: null });
  const answer = useAnswer();
  if (!pause) return null;
  const isPlan = pause.kind === "plan";
  const filled = isPlan || Object.keys(questions).every((key) => (key === "location" ? place.label : answers[key])?.trim());
  return (
    <form aria-label={`Needs you: ${item.scout.role}`}
          onSubmit={(event) => {
            event.preventDefault();
            const body = isPlan ? { pause_id: pause.id }
              : { pause_id: pause.id, answers: { ...answers, ...(questions.location ? { location: place.label } : {}) },
                  place_id: place.id };
            answer.mutate({ runId: item.run.id, body });
          }}
          className="flex flex-wrap items-center gap-3 rounded-[10px] bg-sky-tint px-4 py-3">
      <span className="section-label">Needs you</span>
      <span className="min-w-[240px] flex-1">
        <strong>{item.scout.role} · {item.scout.location_label}</strong>{" "}
        <span className="text-muted">
          {isPlan ? "The agent's plan is ready for your review." : Object.values(questions).join(" ")}
        </span>
      </span>
      {Object.entries(questions).map(([key, question]) => key === "location"
        ? <PlacePicker key={key} label={question} value={place} onChange={setPlace} className="w-full sm:w-56" />
        : <input key={key} aria-label={question} placeholder="Your answer" value={answers[key] ?? ""} maxLength={120}
                 onChange={(event) => setAnswers({ ...answers, [key]: event.target.value })}
                 className="h-9 w-full rounded-lg border border-line bg-white px-3 outline-none focus:border-sky-text sm:w-56" />)}
      <button type="submit" className={BUTTON} disabled={answer.isPending || !filled}>
        {isPlan ? "Approve and run" : "Answer and run"}
      </button>
      {answer.error && <p role="alert" className="m-0 w-full text-red">{answer.error.message}</p>}
    </form>
  );
}

function Row({ item }: { item: ScoutItem }) {
  const run = item.latest_run;
  const active = ACTIVE.has(run?.status ?? "");
  const done = run?.status === "done";
  const took = run && duration(run.started, run.finished);
  return (
    <tr className="border-b border-hairline align-middle hover:bg-hover">
      <td className="px-3 py-3">
        <Link to={`/scouts/${item.id}`} className="text-ink no-underline">
          <span className="block font-semibold">{item.role}</span>
          <span className="text-xs text-muted">{item.location_label}</span>
        </Link>
      </td>
      <td className="px-3 py-3">
        {done && run?.outlook ? (
          <><span className="block font-medium">{run.outlook}</span>
            {run.outlook_confidence && <ConfidenceSignal level={run.outlook_confidence} />}</>
        ) : (
          <><span className="block font-medium">—</span>
            <span className="text-xs text-muted">{active ? "after this run" : run?.status === "needs_input" ? "waiting" : ""}</span></>
        )}
      </td>
      <td className="px-3 py-3">
        <span className="flex items-center gap-2">
          <span className="num min-w-[22px] font-semibold">{run?.ads ?? "—"}</span>
          <Sparkline values={item.history} />
        </span>
      </td>
      <td className="px-3 py-3">
        {run?.pay_band ? payBand(run.pay_band)
          : done ? <span className="text-muted">Too few published ({run?.pay_reported ?? 0})</span>
          : <span className="text-muted">—</span>}
      </td>
      <td className="hidden px-3 py-3 lg:table-cell">
        {run ? (
          <><RunRibbon marks={item.ribbon} active={active} />
            <span className="text-xs text-muted">
              {active ? "Now" : relativeTime(run.started ?? run.last_run)}{took ? ` · ${took}` : ""}
            </span></>
        ) : <span className="text-muted">Not run yet</span>}
      </td>
      <td className="px-3 py-3">{run ? <StatusDot status={run.status} /> : <span className="text-muted">—</span>}</td>
    </tr>
  );
}

export function Overview() {
  const scouts = useScouts();
  const inbox = useInbox();
  const health = useHealth();
  const location = useLocation();
  const initialRole = (location.state as { role?: string } | null)?.role ?? "";
  const items = [...(scouts.data ?? [])].sort((a, b) =>
    (b.latest_run?.last_run ?? b.updated).localeCompare(a.latest_run?.last_run ?? a.updated));
  const running = items.filter((item) => ACTIVE.has(item.latest_run?.status ?? "")).length;
  const waiting = inbox.data?.length ?? 0;
  const left = health.data && Math.max(0, health.data.serpapi_monthly_limit - health.data.serpapi_searches_this_month);
  return (
    <div className="mx-auto flex max-w-[1124px] flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="m-0 text-[22px] font-semibold tracking-tight">Roles you're scouting</h1>
          <p className="m-0 mt-0.5 text-muted">
            {items.length} {items.length === 1 ? "role" : "roles"} · {running} running · {waiting} waiting on you
            {health.data && ` · ${left} of ${health.data.serpapi_monthly_limit} web searches left this month`}
          </p>
        </div>
      </header>
      <NewScout key={location.key} initialRole={initialRole} />
      {inbox.data?.slice(0, 3).map((item) => <NeedsYou key={item.pause?.id ?? item.run.id} item={item} />)}
      <section aria-labelledby="ledger">
        <div className="mb-1.5 flex items-center justify-between">
          <h2 id="ledger" className="section-label">Role ledger</h2>
          <span className="text-xs text-muted">Sorted by last run</span>
        </div>
        {scouts.error && <p role="alert" className="text-red">{scouts.error.message}</p>}
        {scouts.isPending ? <p className="text-muted">Loading…</p> : items.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line p-6 text-center text-muted">
            No roles yet. Type a role and a city above, then press Run.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                  {["Role", "Outlook", "Ads, by run", "Pay band", "Last run", "Status"].map((name) =>
                    <th key={name} scope="col" className={cn("px-3 py-2 font-semibold", name === "Last run" && "hidden lg:table-cell")}>{name}</th>)}
                </tr>
              </thead>
              <tbody>{items.map((item) => <Row key={item.id} item={item} />)}</tbody>
            </table>
          </div>
        )}
        <div className="mt-3 flex flex-wrap gap-4 text-xs text-muted">
          {RIBBON_LEGEND.map(([mark, label]) => (
            <span key={mark} className="inline-flex items-center gap-1.5"><RibbonKey mark={mark} />{label}</span>
          ))}
          <span className="inline-flex items-center gap-1.5">Confidence: three strokes High, two Medium, one Low</span>
        </div>
      </section>
    </div>
  );
}
