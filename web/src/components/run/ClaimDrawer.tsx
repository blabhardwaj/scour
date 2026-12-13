import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import type { Posting, RunDetail } from "@/api/hooks";
import type { Schemas } from "@/api/client";
import { ConfidenceSignal } from "@/components/ConfidenceSignal";
import { relativeTime } from "@/lib/format";

type Claim = Schemas["ClaimOut"];

const DROPS: Record<string, string> = { "right title": "other titles", "right place": "other places",
  "in window": "too old", "matches preferences": "other seniority or work mode", unique: "duplicates" };

function decidedBy(key: string) {
  if (key.startsWith("skill")) return "The model picked skills from each ad's text. A rule kept a skill only if it appears in that ad.";
  if (key.startsWith("title.")) return "A rule grouped titles after removing seniority, levels and team names.";
  if (key === "outlook") return "A rule applied fixed thresholds to the counts. The model only wrote the wording.";
  return "Computed in Python from the kept ads. No model involved.";
}

function Ad({ posting }: { posting: Posting }) {
  return (
    <li className="border-b border-hairline py-2 last:border-0">
      <a href={posting.url ?? undefined} target="_blank" rel="noopener" className="text-ink no-underline hover:underline">
        <strong>{posting.title}</strong> <span className="text-muted">· {posting.company ?? "Unknown employer"}</span>
      </a>
      <span className="block text-xs text-muted">
        {posting.via ?? posting.source}{posting.created && !posting.undated ? ` · ${relativeTime(posting.created)}` : ""}
      </span>
    </li>
  );
}

export function ClaimDrawer({ claimKey, claim, kept, funnel, onClose, onTrace }:
  { claimKey: string; claim: Claim; kept: Posting[]; funnel: RunDetail["funnel"]; onClose: () => void; onTrace: () => void }) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const ids = new Set(claim.posting_ids);
  const counted = kept.filter((posting) => ids.has(posting.id));
  const others = kept.filter((posting) => !ids.has(posting.id));
  const notCounted = claim.numerator != null && claim.denominator != null
    ? Math.max(0, claim.denominator - claim.numerator) : others.length;
  const share = claim.numerator != null && claim.denominator ? Math.round((100 * claim.numerator) / claim.denominator) : null;
  const dropped = (funnel ?? []).slice(1, -1).map((stage, index) => ({
    label: DROPS[stage.stage] ?? stage.stage, count: (funnel?.[index]?.count ?? 0) - stage.count,
  })).filter((item) => item.count > 0);
  const value = typeof claim.value === "string" || typeof claim.value === "number" ? String(claim.value) : null;

  return (
    <div className="fixed inset-0 z-30 flex justify-end">
      <button type="button" aria-label="Close" tabIndex={-1} onClick={onClose} className="absolute inset-0 bg-white/60" />
      <aside role="dialog" aria-modal="true" aria-labelledby="drawer-title"
             className="relative flex h-full w-full max-w-[460px] flex-col gap-5 overflow-y-auto border-l border-hairline bg-white p-6 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="section-label">Evidence lens</p>
            <h2 id="drawer-title" className="m-0 mt-1 text-lg font-semibold">{claim.label}{value ? `: ${value}` : ""}</h2>
          </div>
          <button ref={close} type="button" onClick={onClose} aria-label="Close the evidence lens"
                  className="grid size-8 place-items-center rounded-lg border border-line hover:bg-hover"><X size={15} /></button>
        </div>
        <div className="flex items-start gap-4">
          {claim.numerator != null && claim.denominator != null && (
            <span className="num flex flex-col items-center text-2xl font-semibold leading-tight">
              <span>{claim.numerator}</span><span className="h-px w-10 bg-ink" /><span>{claim.denominator}</span>
            </span>
          )}
          <div className="flex flex-col gap-1.5">
            {claim.formula && <p className="m-0">{claim.formula}{share != null ? <>. <strong>{share}%</strong>.</> : null}</p>}
            <p className="m-0 flex flex-wrap items-center gap-2"><ConfidenceSignal level={claim.confidence} />
              {claim.confidence_reason && <span className="text-xs text-muted">{claim.confidence_reason}</span>}</p>
            {claim.caveats.map((caveat) => <p key={caveat} className="m-0 text-xs text-muted">{caveat}</p>)}
          </div>
        </div>
        <section>
          <h3 className="section-label mb-1">Who decided</h3>
          <p className="m-0">{decidedBy(claimKey)}</p>
        </section>
        <section>
          <h3 className="section-label mb-1">Counted · {claim.posting_ids.length}</h3>
          {counted.length ? <ul className="m-0 list-none p-0">{counted.map((posting) => <Ad key={posting.id} posting={posting} />)}</ul>
            : <p className="m-0 text-muted">This figure is not tied to single ads.</p>}
        </section>
        {notCounted > 0 && (
          <section>
            <h3 className="section-label mb-1">Not counted · {notCounted}</h3>
            <p className="m-0 mb-1 text-muted">Kept ads that are not part of this figure.</p>
            <ul className="m-0 list-none p-0">{others.slice(0, 6).map((posting) => <Ad key={posting.id} posting={posting} />)}</ul>
            {others.length > 6 && <p className="m-0 text-xs text-muted">and {others.length - 6} more</p>}
          </section>
        )}
        {dropped.length > 0 && (
          <section>
            <h3 className="section-label mb-1">Left out before counting</h3>
            <ul className="m-0 list-none p-0">
              {dropped.map((item) => <li key={item.label}><span className="num">{item.count}</span> {item.label}</li>)}
            </ul>
            <p className="m-0 mt-1 text-xs text-muted">Every dropped ad and its reason is in the Evidence tab.</p>
          </section>
        )}
        <p className="m-0 mt-auto text-xs text-muted">
          <button type="button" onClick={onTrace} className="text-navy underline">Open the run trace</button> to see each step behind this figure.
        </p>
      </aside>
    </div>
  );
}
