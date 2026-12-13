import type { ScoutDetail } from "@/api/hooks";
import { ConfidenceSignal } from "@/components/ConfidenceSignal";
import { StatusDot } from "@/components/StatusDot";
import { cn } from "@/lib/cn";
import { duration, payBand, relativeTime } from "@/lib/format";

export function History({ scout, selected, onSelect }:
  { scout: ScoutDetail; selected: string | undefined; onSelect: (runId: string) => void }) {
  return (
    <section aria-label="History" className="overflow-x-auto">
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
                  <span className="block text-xs text-muted">{run.trigger === "suggestion" ? "From a suggestion" : "Started by you"}</span>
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
