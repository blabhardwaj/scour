import { Link, useSearchParams } from "react-router";
import { useCompare, useRuns, type Comparison, type RunItem } from "@/api/hooks";
import type { Schemas } from "@/api/client";
import { cn } from "@/lib/cn";
import { payBand, payValue } from "@/lib/format";

type Claim = Schemas["ClaimOut"];
type Row = Comparison["rows"][number];

const HEADLINE: [string, string][] = [
  ["demand.ads", "Ads kept"], ["demand.employers", "Employers hiring"], ["demand.recent_7d", "Posted in the last 7 days"],
  ["title.recommended", "Title to advertise"], ["pay.band", "Pay band"], ["pay.disclosed_share", "Ads that publish pay"],
  ["outlook", "Hiring outlook"], ["scope.window_days", "Search window"],
];
const GROUPS: [string, string][] = [["skill.", "Skills"], ["channel.", "Where they advertise"], ["employer.", "Employers"]];

function share(claim: Claim | null | undefined) {
  return claim?.numerator != null && claim.denominator ? Math.round((100 * claim.numerator) / claim.denominator) : null;
}

function show(claim: Claim | null | undefined) {
  if (!claim) return <span className="text-muted">—</span>;
  const value = claim.value as unknown;
  if (claim.unit && claim.unit.includes(" per ") && value && typeof value === "object")
    return <>{payBand(value as Schemas["PayBandOut"])}</>;
  if (typeof value === "string") return <>{value}</>;
  if (typeof value === "number") {
    const percent = share(claim);
    if (claim.unit === "%") return <>{value}%</>;
    return <>{value}{claim.unit === "days" ? " days" : ""}{percent != null && claim.unit === "ads" && <span className="text-muted"> · {percent}%</span>}</>;
  }
  return <span className="text-muted">—</span>;
}

function difference(row: Row) {
  const a = share(row.a), b = share(row.b);
  if (a != null && b != null && row.a?.unit === "ads" && row.b?.unit === "ads" && row.key !== "demand.ads") {
    return a === b ? "same share" : `${b > a ? "+" : "−"}${Math.abs(b - a)} pts`;
  }
  const x = row.a?.value as unknown, y = row.b?.value as unknown;
  if (row.key === "pay.band" && x && y && row.a?.unit === row.b?.unit) {
    const p = x as Schemas["PayBandOut"], q = y as Schemas["PayBandOut"];
    return `median ${payValue(p.currency, p.interval, p.median)} vs ${payValue(q.currency, q.interval, q.median)}`;
  }
  const points = row.a?.unit === "%" ? " pts" : "";
  if (typeof x === "number" && typeof y === "number") return x === y ? "same" : `${y > x ? "+" : "−"}${Math.abs(y - x)}${points}`;
  return "";
}

function label(run: RunItem) {
  return `${run.role} · ${run.location_label} · run ${run.number}`;
}

function Picker({ name, value, runs, onChange }: { name: string; value: string; runs: RunItem[]; onChange: (id: string) => void }) {
  return (
    <label className="flex min-w-0 flex-1 flex-col gap-1">
      <span className="section-label">{name}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}
              className="h-9 w-full min-w-0 rounded-lg border border-line bg-white px-2">
        <option value="">Choose a finished run</option>
        {runs.map((run) => <option key={run.id} value={run.id}>{label(run)}</option>)}
      </select>
    </label>
  );
}

function Table({ title, rows, data }: { title: string; rows: { key: string; name: string; row: Row }[]; data: Comparison }) {
  if (rows.length === 0) return null;
  return (
    <section aria-label={title} className="overflow-x-auto">
      <table className="w-full min-w-[560px] border-collapse text-left">
        <caption className="section-label mb-1.5 text-left">{title}</caption>
        <thead>
          <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
            <th scope="col" className="w-[30%] px-3 py-2 font-semibold">Measure</th>
            <th scope="col" className="px-3 py-2 font-semibold">{data.a.scout.location_label} · run {data.a.run.number}</th>
            <th scope="col" className="px-3 py-2 font-semibold">{data.b.scout.location_label} · run {data.b.run.number}</th>
            <th scope="col" className="px-3 py-2 font-semibold">B against A</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, name, row }) => (
            <tr key={key} className="border-b border-hairline">
              <th scope="row" className="px-3 py-2 font-medium">{name}</th>
              <td className="px-3 py-2">{show(row.a)}</td>
              <td className="px-3 py-2">{show(row.b)}</td>
              <td className="px-3 py-2 text-muted">{difference(row)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function warnings(data: Comparison) {
  const notes: string[] = [];
  const pay = data.rows.find((row) => row.key === "pay.band");
  if (pay?.a?.unit && pay.b?.unit && pay.a.unit !== pay.b.unit) notes.push(`Pay is in ${pay.a.unit} for A and ${pay.b.unit} for B, so the bands are not comparable.`);
  const window = data.rows.find((row) => row.key === "scope.window_days");
  if (window?.a?.value !== window?.b?.value) notes.push("The two runs searched different windows, so counts are not like for like.");
  if (data.a.scout.role.toLowerCase() !== data.b.scout.role.toLowerCase()) notes.push("The roles differ.");
  return notes;
}

export function Compare() {
  const [params, setParams] = useSearchParams();
  const a = params.get("a") ?? "", b = params.get("b") ?? "";
  const runs = useRuns("done").data ?? [];
  const compare = useCompare(a || null, b || null);
  const data = compare.data;
  const set = (key: "a" | "b", value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    setParams(next);
  };
  const byKey = new Map(data?.rows.map((row) => [row.key, row]) ?? []);
  const headline = HEADLINE.flatMap(([key, name]) => byKey.get(key) ? [{ key, name, row: byKey.get(key)! }] : []);
  return (
    <div className="mx-auto flex max-w-[1124px] flex-col gap-6">
      <header>
        <h1 className="m-0 text-[22px] font-semibold tracking-tight">Compare two runs</h1>
        <p className="m-0 mt-0.5 text-muted">Put two briefs side by side, for example the same role in two cities, or one role before and after.</p>
      </header>
      <div className="flex flex-col gap-3 sm:flex-row">
        <Picker name="A" value={a} runs={runs} onChange={(id) => set("a", id)} />
        <Picker name="B" value={b} runs={runs} onChange={(id) => set("b", id)} />
      </div>
      {a && a === b && <p role="status" className="m-0 text-muted">Choose two different runs.</p>}
      {compare.error && <p role="alert" className="text-red">{compare.error.message}</p>}
      {!a || !b ? <p className="rounded-xl border border-dashed border-line p-6 text-center text-muted">Choose a run for A and for B.</p>
        : compare.isPending ? <p className="text-muted">Loading…</p> : data && (
        <>
          <p className="m-0">
            <Link to={`/scouts/${data.a.scout.id}?run=${data.a.run.id}`}>A: {data.a.scout.role} in {data.a.scout.location_label}</Link>
            {" "}against{" "}
            <Link to={`/scouts/${data.b.scout.id}?run=${data.b.run.id}`}>B: {data.b.scout.role} in {data.b.scout.location_label}</Link>
          </p>
          {warnings(data).map((note) => <p key={note} role="note" className="m-0 rounded-lg border border-hairline px-3 py-2">{note}</p>)}
          <Table title="Headline" rows={headline} data={data} />
          {GROUPS.map(([prefix, title]) => {
            const rows = data.rows.filter((row) => row.key.startsWith(prefix))
              .map((row) => ({ key: row.key, name: (row.a ?? row.b)?.label ?? row.key, row }))
              .sort((x, y) => Math.max(share(y.row.a) ?? 0, share(y.row.b) ?? 0) - Math.max(share(x.row.a) ?? 0, share(x.row.b) ?? 0))
              .slice(0, 12);
            return <Table key={prefix} title={title} rows={rows} data={data} />;
          })}
          <p className={cn("m-0 text-xs text-muted")}>Shares are of each run's kept ads. Click a run above to open its evidence.</p>
        </>
      )}
    </div>
  );
}
