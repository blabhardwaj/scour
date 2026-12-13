import type { ScoutDetail } from "@/api/hooks";
import { ConfidenceSignal } from "@/components/ConfidenceSignal";
import { Sparkline } from "@/components/Sparkline";
import { StatusDot } from "@/components/StatusDot";
import { cn } from "@/lib/cn";
import { duration, payBand, payValue, relativeTime } from "@/lib/format";

function Trend({ scout }: { scout: ScoutDetail }) {
  const done = [...scout.runs].reverse().filter((run) => run.summary.ads != null);
  if (done.length < 2) return null;
  const ads = done.map((run) => run.summary.ads ?? 0);
  const latest = done.at(-1)?.summary.pay_band;
  const pay = latest ? done.flatMap((run) => run.summary.pay_band && run.summary.pay_band.currency === latest.currency
    && run.summary.pay_band.interval === latest.interval ? [{ number: run.number, median: run.summary.pay_band.median }] : []) : [];
  return (
    <div className="mb-4 flex flex-wrap gap-x-10 gap-y-3">
      <p className="m-0 flex items-center gap-3">
        <span className="text-muted">Ads by run</span><Sparkline values={ads} />
        <span>{ads.join(" → ")}</span>
      </p>
      {latest && pay.length >= 2 && (
        <p className="m-0 flex items-center gap-3">
          <span className="text-muted">Median pay</span><Sparkline values={pay.map((item) => item.median)} />
          <span>{pay.map((item, index) => {
            const text = payValue(latest.currency, latest.interval, item.median);
            return index === pay.length - 1 ? text : text.replace(/ (a|an) \w+$/, "");
          }).join(" → ")}</span>
        </p>
      )}
    </div>
  );
}

export function History({ scout, selected, onSelect }:
  { scout: ScoutDetail; selected: string | undefined; onSelect: (runId: string) => void }) {
  return (
    <section aria-label="History" className="overflow-x-auto">
      <Trend scout={scout} />
      <table className="w-full min-w-[640px] border-collapse text-left">
        <thead>
          <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
            {["Run", "When", "Ads", "Outlook", "Pay band", "Status"].map((name) =>
              <th key={name} scope="col" className="px-3 py-2 font-semibold">{name}</th>)}
          </tr>
        </thead>
        <tbody>
          {scout.runs.map((run) => {
            const took = duration(run.started, run.finished);
            return (
              <tr key={run.id} className={cn("border-b border-hairline hover:bg-hover", run.id === selected && "bg-sky-tint")}>
                <td className="px-3 py-2.5">
                  <button type="button" onClick={() => onSelect(run.id)} aria-current={run.id === selected}
                          className="font-semibold text-navy underline-offset-2 hover:underline">Run {run.number}</button>
                  <span className="block text-xs text-muted">{run.trigger === "suggestion" ? "From a suggestion" : run.trigger === "schedule" ? "Weekly schedule" : "Started by you"}</span>
                </td>
                <td className="px-3 py-2.5 text-muted">{relativeTime(run.started ?? run.created)}{took ? ` · ${took}` : ""}</td>
                <td className="num px-3 py-2.5 font-semibold">{run.summary.ads ?? "—"}</td>
                <td className="px-3 py-2.5">{run.summary.outlook
                  ? <span className="flex items-center gap-2">{run.summary.outlook}
                      {run.summary.outlook_confidence && <ConfidenceSignal level={run.summary.outlook_confidence} />}</span>
                  : <span className="text-muted">—</span>}</td>
                <td className="px-3 py-2.5">{run.summary.pay_band ? payBand(run.summary.pay_band)
                  : <span className="text-muted">{run.status === "done" ? `Too few published (${run.summary.pay_reported ?? 0})` : "—"}</span>}</td>
                <td className="px-3 py-2.5"><StatusDot status={run.status} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
