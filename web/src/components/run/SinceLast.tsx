import type { Schemas } from "@/api/client";
import { payValue } from "@/lib/format";

type Changes = Schemas["Changes"];

function move(before: number, after: number) {
  if (after === before) return "no change";
  const share = before ? Math.round((100 * Math.abs(after - before)) / before) : null;
  return `${after > before ? "up" : "down"} ${Math.abs(after - before)}${share != null ? ` (${share}%)` : ""}`;
}

function payMove(pay: NonNullable<Changes["pay"]>) {
  const before = payValue(pay.currency, pay.interval, pay.median_before);
  const after = payValue(pay.currency, pay.interval, pay.median_after);
  if (before === after) return `${after}, about the same`;
  return `${before} → ${after}, ${pay.median_after > pay.median_before ? "up" : "down"}`;
}

export function SinceLast({ changes, onPickRun }: { changes: Changes; onPickRun: (runId: string) => void }) {
  const pay = changes.pay;
  const rows: [string, string][] = [
    ["Ads", `${changes.ads_before} → ${changes.ads_after}, ${move(changes.ads_before, changes.ads_after)}`],
    ["Median pay", pay ? payMove(pay) : changes.pay_note ?? "No pay band in either run"],
    ["Outlook", changes.outlook_before === changes.outlook_after ? `${changes.outlook_after ?? "—"}, no change`
      : `${changes.outlook_before ?? "—"} → ${changes.outlook_after ?? "—"}`],
    ["Top skills", [changes.skills_added.length ? `new: ${changes.skills_added.join(", ")}` : "",
      changes.skills_dropped.length ? `dropped: ${changes.skills_dropped.join(", ")}` : ""].filter(Boolean).join(" · ") || "same top five"],
  ];
  return (
    <section aria-labelledby="since" className="rounded-xl border border-hairline px-4 py-3">
      <h2 id="since" className="section-label mb-2">
        What changed since{" "}
        <button type="button" onClick={() => onPickRun(changes.previous_run_id)} className="font-semibold uppercase text-navy underline underline-offset-2">
          run {changes.previous_number}
        </button>
      </h2>
      <dl className="m-0 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
        {rows.map(([label, text]) => (
          <div key={label} className="flex flex-col sm:flex-row sm:gap-2">
            <dt className="shrink-0 text-muted sm:w-24">{label}</dt>
            <dd className="m-0">{text}</dd>
          </div>
        ))}
      </dl>
      {changes.notes.length > 0 && <p className="m-0 mt-2 text-xs text-muted">{changes.notes.join(" ")}</p>}
    </section>
  );
}
