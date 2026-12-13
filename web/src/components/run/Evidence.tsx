import { useState } from "react";
import { usePostings } from "@/api/hooks";
import { payRange, relativeTime } from "@/lib/format";
import { SECONDARY } from "@/lib/ui";

const FATES: [string, string][] = [["kept", "Kept"], ["", "All ads"], ["title_mismatch", "Other title"],
  ["location_mismatch", "Other place"], ["too_old", "Too old"], ["seniority_mismatch", "Other seniority"],
  ["work_mode_mismatch", "Other work mode"], ["duplicate", "Duplicate"], ["unparseable", "Unreadable"]];
const SOURCES = ["", "Google Jobs", "Ashby", "Greenhouse", "Lever"];
const PAGE = 50;
const FIELD = "h-9 rounded-lg border border-line bg-white px-2.5 outline-none focus:border-sky-text";

export function Evidence({ runId }: { runId: string }) {
  const [fate, setFate] = useState("kept");
  const [source, setSource] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const page = usePostings(runId, { fate, source, q: q.trim(), offset, limit: PAGE });
  const total = page.data?.total ?? 0;
  const label = FATES.find(([key]) => key === fate)?.[1] ?? "";
  return (
    <section aria-label="Evidence" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Which ads" value={fate} className={FIELD} onChange={(event) => { setFate(event.target.value); setOffset(0); }}>
          {FATES.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
        <select aria-label="Source" value={source} className={FIELD} onChange={(event) => { setSource(event.target.value); setOffset(0); }}>
          {SOURCES.map((name) => <option key={name} value={name}>{name || "All sources"}</option>)}
        </select>
        <input aria-label="Search title or employer" placeholder="Title or employer" value={q} className={`${FIELD} min-w-0 flex-1 sm:max-w-[260px]`}
               onChange={(event) => { setQ(event.target.value); setOffset(0); }} />
        <span className="ml-auto text-muted">{total} {label.toLowerCase()} {total === 1 ? "ad" : "ads"}</span>
      </div>
      {page.error && <p role="alert" className="text-red">{page.error.message}</p>}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] border-collapse text-left">
          <thead>
            <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
              {["Ad", "Employer", "Place", "Source", "Posted", "Pay", "What happened"].map((name) =>
                <th key={name} scope="col" className="px-2.5 py-2 font-semibold">{name}</th>)}
            </tr>
          </thead>
          <tbody>
            {page.data?.items.map((posting) => (
              <tr key={posting.id} className="border-b border-hairline align-top hover:bg-hover">
                <td className="max-w-[260px] px-2.5 py-2">
                  {posting.url ? <a href={posting.url} target="_blank" rel="noopener" className="text-ink">{posting.title}</a> : posting.title}
                </td>
                <td className="px-2.5 py-2">{posting.company ?? "—"}</td>
                <td className="px-2.5 py-2 text-muted">{posting.location ?? "—"}</td>
                <td className="px-2.5 py-2 text-muted">{posting.source}{posting.via ? ` · ${posting.via}` : ""}</td>
                <td className="px-2.5 py-2 text-muted">{posting.created && !posting.undated ? relativeTime(posting.created) : "No date"}</td>
                <td className="px-2.5 py-2">{payOf(posting.pay)}</td>
                <td className="px-2.5 py-2 text-muted">{posting.fate === "kept" ? "Kept" : posting.fate_reason ?? posting.fate}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {total > PAGE && (
        <div className="flex items-center gap-2">
          <button type="button" className={SECONDARY} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
          <span className="num text-muted">{offset + 1}–{Math.min(total, offset + PAGE)} of {total}</span>
          <button type="button" className={SECONDARY} disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next</button>
        </div>
      )}
    </section>
  );
}

function payOf(pay: Record<string, unknown> | null) {
  if (!pay || typeof pay.minimum !== "number" || typeof pay.maximum !== "number") return <span className="text-muted">—</span>;
  return payRange(String(pay.currency), String(pay.interval), pay.minimum, pay.maximum);
}
