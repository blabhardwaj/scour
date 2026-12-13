import { Fragment } from "react";
import { ExternalLink } from "lucide-react";
import { usePostings, useRunAgainWith, type Posting, type RunDetail } from "@/api/hooks";
import type { Schemas } from "@/api/client";
import { ConfidenceSignal } from "@/components/ConfidenceSignal";
import { ClaimDrawer } from "@/components/run/ClaimDrawer";
import { SieveBars } from "@/components/run/Live";
import { SinceLast } from "@/components/run/SinceLast";
import { cn } from "@/lib/cn";
import { payBand, payRange, relativeTime } from "@/lib/format";
import { SECONDARY } from "@/lib/ui";

type Claim = Schemas["ClaimOut"];
type Item = { label: string; count: number; confidence: string; evidence: number[] };
type PayValue = { currency: string; interval: string; minimum: number; maximum: number };
type Brief = {
  summary: string; matched_postings: number; recommended_title: string | null; title_groups: Item[]; skills: Item[];
  channels: Item[]; pay_band: Schemas["PayBandOut"] | null; pay_reported: number; pay_values: PayValue[];
  hiring_outlook: string; outlook_confidence: string; outlook_reason: string; recent_7_days: number;
  employers: number; analysed_postings: number; notes: string[];
};
type Card = { id: string; name: string; headline: string; detail: string; claim: string; squares: string; count: string };

const CITATION = /\s*\[\[([a-z0-9_.-]+)\]\]/g;

function findClaim(claims: Record<string, Claim>, prefix: string, label: string | undefined) {
  return Object.keys(claims).find((key) => key.startsWith(prefix) && claims[key]?.label === label);
}

function ratio(claim: Claim | undefined, unit = "ads") {
  return claim?.numerator != null && claim.denominator ? `${claim.numerator} / ${claim.denominator} ${unit}` : "";
}

function cards(brief: Brief, claims: Record<string, Claim>): Card[] {
  const found: Card[] = [];
  const title = claims["title.recommended"];
  if (brief.recommended_title && title) {
    const others = brief.title_groups.slice(1, 3).map((group) => `${group.label} (${group.count})`).join(", ");
    found.push({ id: "title", name: "Title to advertise", headline: brief.recommended_title,
      detail: others ? `Also used: ${others}.` : "The only title group found.", claim: "title.recommended",
      squares: "title.recommended", count: ratio(title) });
  }
  const skills = brief.skills.slice(0, 4);
  const skillKey = findClaim(claims, "skill.", skills[0]?.label);
  if (skillKey) {
    found.push({ id: "skills", name: "Top skills", headline: skills.map((skill) => skill.label).join(" · "),
      detail: skills.map((skill) => `${skill.label} in ${skill.count}`).join(", ") + ` of ${brief.analysed_postings} ads read.`,
      claim: skillKey, squares: skillKey, count: `${skills[0]?.label} ${ratio(claims[skillKey], "")}`.trim() });
  }
  const pay = brief.pay_band ? "pay.band" : claims["pay.values"] ? "pay.values" : "pay.disclosed_share";
  if (claims[pay]) {
    const values = brief.pay_values.slice(0, 3).map((value) => payRange(value.currency, value.interval, value.minimum, value.maximum));
    found.push({ id: "pay", name: "Pay", headline: brief.pay_band ? payBand(brief.pay_band) : "Too few for a band",
      detail: brief.pay_band ? `Median ${payRange(brief.pay_band.currency, brief.pay_band.interval, brief.pay_band.median, brief.pay_band.median)}, middle half of ${brief.pay_band.count} ads with pay.`
        : `${values.length ? `Published: ${values.join(", ")}. ` : ""}A band needs 5 ads with pay in one currency and period.`,
      claim: pay, squares: pay, count: ratio(claims[pay]) });
  }
  if (claims.outlook) {
    found.push({ id: "outlook", name: "Hiring outlook", headline: brief.hiring_outlook, detail: brief.outlook_reason,
      claim: "outlook", squares: "demand.recent_7d", count: claims["demand.recent_7d"]
        ? `${claims["demand.recent_7d"].numerator ?? brief.recent_7_days} / ${brief.matched_postings} this week` : "" });
  }
  const channels = brief.channels.slice(0, 3);
  const channelKey = findClaim(claims, "channel.", channels[0]?.label);
  if (channelKey) {
    found.push({ id: "channels", name: "Where they advertise",
      headline: channels.map((channel) => `${channel.label} ${channel.count}`).join(" · "),
      detail: brief.channels.slice(3).map((channel) => `${channel.label} ${channel.count}`).join(", ") || "No other channels.",
      claim: channelKey, squares: channelKey, count: `${ratio(claims[channelKey])} on ${channels[0]?.label}` });
  }
  return found;
}

function Squares({ kept, ids, onOpen, size = "sm" }:
  { kept: Posting[]; ids: Set<string>; onOpen?: (posting: Posting) => void; size?: "sm" | "lg" }) {
  return (
    <span className={cn("flex flex-wrap", size === "lg" ? "gap-1.5" : "max-w-[150px] gap-[3px]")}>
      {kept.map((posting) => {
        const filled = ids.has(posting.id);
        const box = cn("rounded-[3px] border", size === "lg" ? "size-5" : "size-2.5",
          filled ? "border-navy bg-navy" : "border-line bg-white");
        return onOpen
          ? <button key={posting.id} type="button" className={box} onClick={() => onOpen(posting)}
                    aria-label={`${posting.title} at ${posting.company ?? "unknown employer"}${filled ? ", in this figure" : ""}`} />
          : <span key={posting.id} className={box} aria-hidden="true" />;
      })}
    </span>
  );
}

function Lens({ claim, kept, funnel }: { claim: Claim | undefined; kept: Posting[]; funnel: RunDetail["funnel"] }) {
  const ids = new Set(claim?.posting_ids ?? []);
  const matching = kept.filter((posting) => ids.has(posting.id));
  return (
    <aside aria-label="Evidence for the selected answer" className="flex flex-col gap-4 self-start rounded-xl border border-hairline p-4 lg:sticky lg:top-4">
      <h2 className="section-label">The {kept.length} ads{claim ? ` · ${claim.label} highlighted` : ""}</h2>
      <Squares kept={kept} ids={ids} size="lg" onOpen={(posting) => posting.url && window.open(posting.url, "_blank", "noopener")} />
      <p className="m-0 text-xs text-muted">Filled ads are counted in this figure. Click a square to open the ad.</p>
      {claim && (
        <div className="flex flex-col gap-1.5 border-t border-hairline pt-3">
          {claim.formula && <p className="m-0"><span className="text-muted">How: </span>{claim.formula}</p>}
          <p className="m-0 flex flex-wrap items-center gap-2"><ConfidenceSignal level={claim.confidence} />
            {claim.confidence_reason && <span className="text-xs text-muted">{claim.confidence_reason}</span>}</p>
          {claim.caveats.map((caveat) => <p key={caveat} className="m-0 text-xs text-muted">{caveat}</p>)}
        </div>
      )}
      {matching.length > 0 && (
        <ul className="m-0 list-none border-t border-hairline p-0">
          {matching.slice(0, 8).map((posting) => (
            <li key={posting.id} className="flex items-baseline justify-between gap-3 border-b border-hairline py-2 last:border-0">
              <a href={posting.url ?? undefined} target="_blank" rel="noopener" className="min-w-0 text-ink no-underline hover:underline">
                <strong>{posting.title}</strong> <span className="text-muted">· {posting.company}</span>
              </a>
              <span className="shrink-0 text-xs text-muted">
                {posting.via ?? posting.source}{posting.created && !posting.undated ? ` · ${relativeTime(posting.created)}` : ""}
              </span>
            </li>
          ))}
          {matching.length > 8 && <li className="pt-2 text-xs text-muted">and {matching.length - 8} more in the Evidence tab</li>}
        </ul>
      )}
      {funnel && (
        <div className="border-t border-hairline pt-3">
          <h3 className="section-label mb-2">Sieve · {funnel[0]?.count} found → {funnel[funnel.length - 2]?.count ?? 0} kept</h3>
          <SieveBars funnel={funnel} />
        </div>
      )}
    </aside>
  );
}

function Summary({ text, claims, onSelect }: { text: string; claims: Record<string, Claim>; onSelect: (key: string) => void }) {
  const parts = text.split(CITATION);
  const order: string[] = [];
  return (
    <p className="m-0 max-w-[760px] text-[15px] leading-relaxed">
      {parts.map((part, index) => {
        if (index % 2 === 0) return <Fragment key={index}>{part}</Fragment>;
        if (!claims[part]) return null;
        if (!order.includes(part)) order.push(part);
        return (
          <button key={index} type="button" onClick={() => onSelect(part)} aria-label={`Evidence: ${claims[part]?.label}`}
                  className="num mx-0.5 rounded bg-sky-tint px-1 align-super text-[10px] text-sky-text hover:bg-hover">
            {order.indexOf(part) + 1}
          </button>
        );
      })}
    </p>
  );
}

export function Answers({ scoutId, run, selected, drawer, onSelect, onOpen, onClose, onTrace, onPickRun }:
  { scoutId: string; run: RunDetail; selected: string | null; drawer: boolean; onSelect: (key: string) => void;
    onOpen: (key: string) => void; onClose: () => void; onTrace: () => void; onPickRun: (runId: string) => void }) {
  const kept = usePostings(run.id, { fate: "kept", limit: 200 }).data?.items ?? [];
  const again = useRunAgainWith(scoutId);
  const brief = (run.brief?.brief ?? null) as Brief | null;
  if (!brief) return <p className="text-muted">This run has no brief.</p>;
  const claims = run.claims;
  const list = cards(brief, claims);
  const active = selected && claims[selected] ? selected : list[0]?.claim;
  return (
    <div className="flex flex-col gap-6">
      <Summary text={brief.summary} claims={claims} onSelect={onOpen} />
      {run.changes && <SinceLast changes={run.changes} onPickRun={onPickRun} />}
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_420px]">
        <section aria-labelledby="answers" className="min-w-0">
          <h2 id="answers" className="section-label mb-1 px-3">Answers · each links to its evidence</h2>
          <ul className="m-0 list-none p-0">
            {list.map((card) => {
              const claim = claims[card.claim];
              const on = active === card.claim;
              return (
                <li key={card.id} className={cn("grid gap-x-4 gap-y-2 border-t border-l-[3px] border-t-hairline px-3 py-4 sm:grid-cols-[150px_1fr_160px]",
                  on ? "border-l-navy bg-hover" : "border-l-transparent hover:bg-hover")}>
                  <button type="button" onClick={() => onSelect(card.claim)} aria-pressed={on}
                          className="grid gap-x-4 gap-y-2 text-left sm:col-span-2 sm:grid-cols-[150px_1fr]">
                    <span className="section-label pt-1 text-left">{card.name}</span>
                    <span className="min-w-0 text-left">
                      <span className="block text-[17px] font-semibold">{card.headline}</span>
                      <span className="block text-muted">{card.detail}</span>
                    </span>
                  </button>
                  <button type="button" onClick={() => onOpen(card.claim)} aria-label={`Open the evidence for ${card.name.toLowerCase()}`}
                          className="flex flex-col items-start gap-1.5 rounded-md text-left hover:underline">
                    {card.count && <span className="text-xs font-semibold tabular-nums">{card.count}</span>}
                    <Squares kept={kept} ids={new Set(claims[card.squares]?.posting_ids ?? [])} />
                    {claim && <ConfidenceSignal level={claim.confidence} />}
                  </button>
                </li>
              );
            })}
          </ul>
          {run.suggestions.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-t border-hairline px-3 pt-4">
              <h2 className="section-label mr-2">Next moves</h2>
              {run.suggestions.map((suggestion) => (
                <button key={suggestion.key} type="button" className={SECONDARY} disabled={again.isPending || !suggestion.action}
                        onClick={() => again.mutate({ ...(suggestion.action ?? {}), from_suggestion: suggestion.key })}>
                  + {suggestion.text}
                </button>
              ))}
            </div>
          )}
          {again.error && <p role="alert" className="text-red">{again.error.message}</p>}
          {brief.notes.length > 0 && (
            <details className="mt-4 px-3 text-muted">
              <summary className="cursor-pointer">Run notes ({brief.notes.length})</summary>
              <ul className="mt-2 pl-4">{brief.notes.map((note) => <li key={note}>{note}</li>)}</ul>
            </details>
          )}
        </section>
        <Lens claim={active ? claims[active] : undefined} kept={kept} funnel={run.funnel} />
      </div>
      {drawer && selected && claims[selected] && (
        <ClaimDrawer claimKey={selected} claim={claims[selected]} kept={kept} funnel={run.funnel}
                     onClose={onClose} onTrace={onTrace} />
      )}
      <p className="m-0 flex items-center gap-1 text-xs text-muted"><ExternalLink size={12} aria-hidden="true" />
        Every number comes from the {brief.matched_postings} kept ads. Squares open the original ad.</p>
    </div>
  );
}
