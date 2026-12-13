import { useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { useCreateScout, useHealth, useInbox, useScouts, type ScoutItem } from "@/api/hooks";
import { ConfidenceSignal } from "@/components/ConfidenceSignal";
import { NeedsYou } from "@/components/NeedsYou";
import { PlacePicker, type Place } from "@/components/PlacePicker";
import { RibbonKey, RIBBON_LEGEND, RunRibbon } from "@/components/RunRibbon";
import { Sparkline } from "@/components/Sparkline";
import { StatusDot } from "@/components/StatusDot";
import { cn } from "@/lib/cn";
import { duration, payBand, relativeTime } from "@/lib/format";
import { BUTTON } from "@/lib/ui";

const ACTIVE = new Set(["queued", "running"]);

function NewScout({ initialRole }: { initialRole: string }) {
  const [role, setRole] = useState(initialRole);
  const [place, setPlace] = useState<Place>({ label: "", id: null });
  const create = useCreateScout();
  const navigate = useNavigate();
  const roleInput = useRef<HTMLInputElement>(null);
  return (
    <form id="new-scout" aria-label="Scout a new role"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate({ role: role.trim(), location_label: place.label.trim(), place_id: place.id, run: true },
              { onSuccess: (created) => navigate(`/scouts/${created.scout.id}`) });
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

function Outlook({ run }: { run: ScoutItem["latest_run"] }) {
  if (run?.status === "done" && run.outlook) return (
    <><span className="block font-medium">{run.outlook}</span>
      {run.outlook_confidence && <ConfidenceSignal level={run.outlook_confidence} />}</>
  );
  return (
    <><span className="block font-medium">—</span>
      <span className="text-xs text-muted">
        {ACTIVE.has(run?.status ?? "") ? "after this run" : run?.status === "needs_input" ? "waiting" : ""}
      </span></>
  );
}

function Pay({ run }: { run: ScoutItem["latest_run"] }) {
  if (run?.pay_band) return <>{payBand(run.pay_band)}</>;
  if (run?.status === "done") return <span className="text-muted">Too few published ({run.pay_reported ?? 0})</span>;
  return <span className="text-muted">—</span>;
}

function Card({ item }: { item: ScoutItem }) {
  const run = item.latest_run;
  return (
    <li>
      <Link to={`/scouts/${item.id}`} className="flex flex-col gap-2 border-b border-hairline py-3 text-ink no-underline">
        <span className="flex items-start justify-between gap-3">
          <span><span className="block font-semibold">{item.role}</span>
            <span className="text-xs text-muted">{item.location_label}</span></span>
          {run && <StatusDot status={run.status} />}
        </span>
        <span className="grid grid-cols-3 gap-3">
          <span><Outlook run={run} /></span>
          <span><span className="num block font-semibold">{run?.ads ?? "—"}</span>
            <span className="text-xs text-muted">ads</span></span>
          <span className="text-xs"><Pay run={run} /></span>
        </span>
      </Link>
    </li>
  );
}

function Row({ item }: { item: ScoutItem }) {
  const run = item.latest_run;
  const active = ACTIVE.has(run?.status ?? "");
  const took = run && duration(run.started, run.finished);
  return (
    <tr className="border-b border-hairline align-middle hover:bg-hover">
      <td className="px-3 py-3">
        <Link to={`/scouts/${item.id}`} className="text-ink no-underline">
          <span className="block font-semibold">{item.role}</span>
          <span className="text-xs text-muted">{item.location_label}</span>
        </Link>
      </td>
      <td className="px-3 py-3"><Outlook run={run} /></td>
      <td className="px-3 py-3">
        <span className="flex items-center gap-2">
          <span className="num min-w-[22px] font-semibold">{run?.ads ?? "—"}</span>
          <Sparkline values={item.history} />
        </span>
      </td>
      <td className="px-3 py-3"><Pay run={run} /></td>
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
          <>
          <ul className="m-0 list-none p-0 sm:hidden">{items.map((item) => <Card key={item.id} item={item} />)}</ul>
          <div className="hidden overflow-x-auto sm:block">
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
          </>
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
