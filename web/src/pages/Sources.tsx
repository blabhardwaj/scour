import { Link } from "react-router";
import { useHealth } from "@/api/hooks";
import type { Schemas } from "@/api/client";
import { relativeTime } from "@/lib/format";
import { cn } from "@/lib/cn";

type Health = Schemas["HealthOut"];
type Day = Schemas["SourceDay"];

const PROVIDERS: { source: string; label: string; note: string; history: Day["source"]; cost: string }[] = [
  { source: "Google Jobs", label: "Google Jobs via SerpApi", note: "LinkedIn, Naukri, Indeed and company sites",
    history: "Google Jobs", cost: "1 search a page" },
  { source: "Greenhouse", label: "Greenhouse boards", note: "Public employer boards", history: "Employer boards", cost: "Free" },
  { source: "Ashby", label: "Ashby boards", note: "Public employer boards", history: "Employer boards", cost: "Free" },
  { source: "Lever", label: "Lever boards", note: "Public employer boards", history: "Employer boards", cost: "Free" },
];

function lastDays(count: number) {
  const days: string[] = [];
  for (let back = count - 1; back >= 0; back--) days.push(new Date(Date.now() - back * 86_400_000).toISOString().slice(0, 10));
  return days;
}

function dayState(day: Day | undefined) {
  if (!day || day.ok + day.failed === 0) return { colour: "bg-hairline", text: "no searches" };
  if (day.failed === 0) return { colour: "bg-navy", text: `${day.ok} ok` };
  if (day.ok === 0) return { colour: "bg-red", text: `${day.failed} failed` };
  return { colour: "bg-sky", text: `${day.ok} ok, ${day.failed} failed` };
}

function Strip({ days, source }: { days: Day[]; source: Day["source"] }) {
  const byDay = new Map(days.filter((day) => day.source === source).map((day) => [day.day, day]));
  const states = lastDays(14).map((when) => ({ when, ...dayState(byDay.get(when)) }));
  const label = states.map((state) => `${state.when}: ${state.text}`).join("; ");
  return (
    <span role="img" aria-label={`${source} searches, last 14 days. ${label}`} className="inline-flex gap-[3px]">
      {states.map((state) => <span key={state.when} title={`${state.when}: ${state.text}`} className={cn("h-4 w-[5px] rounded-sm", state.colour)} />)}
    </span>
  );
}

function today(rows: Schemas["SourceOut"][]) {
  if (rows.length === 0) return { text: "Not checked yet", tone: "text-muted" };
  const day = new Date().toISOString().slice(0, 10);
  const checked = rows.filter((row) => row.last_checked.startsWith(day));
  if (checked.length === 0) {
    const last = rows.map((row) => row.last_checked).sort().at(-1)!;
    return { text: `Not checked today · last ${relativeTime(last).toLowerCase()}`, tone: "text-muted" };
  }
  const up = checked.filter((row) => !row.last_error).length;
  const only = rows.length === 1 ? rows[0] : undefined;
  if (only && only.board === only.source) {
    return up ? { text: "Working", tone: "" } : { text: `Failed: ${only.last_error}`, tone: "text-red" };
  }
  return { text: `${up} of ${checked.length} up`, tone: up === checked.length ? "" : up === 0 ? "text-red" : "text-sky-text" };
}

function Quota({ health }: { health: Health }) {
  const used = health.serpapi_searches_this_month;
  const limit = health.serpapi_monthly_limit;
  const left = Math.max(0, limit - used);
  const now = new Date();
  const month = now.toLocaleString("en-GB", { month: "long" });
  const reset = new Date(now.getFullYear(), now.getMonth() + 1, 1).toLocaleString("en-GB", { day: "numeric", month: "short" });
  return (
    <section aria-labelledby="quota" className="flex flex-col gap-2">
      <h2 id="quota" className="section-label">Web searches · {month}</h2>
      <p className="m-0"><span className="text-[28px] font-semibold tracking-tight">{left}</span>
        <span className="ml-1.5 text-muted">left of {limit} · resets {reset}</span></p>
      <div role="meter" aria-label="Web searches used this month" aria-valuemin={0} aria-valuemax={limit} aria-valuenow={used}
           className="h-1 overflow-hidden rounded-full bg-hairline">
        <div className={cn("h-full", left === 0 ? "bg-red" : "bg-navy")} style={{ width: `${Math.min(100, (used / limit) * 100)}%` }} />
      </div>
      <p className="m-0 text-xs text-muted">{used} used. Runs stop using web search when none are left, and the brief says so.</p>
    </section>
  );
}

function Tokens({ health }: { health: Health }) {
  const tokens = health.groq_tokens_today;
  const short = tokens >= 1000 ? `${(tokens / 1000).toFixed(1)}k` : String(tokens);
  return (
    <section aria-labelledby="tokens" className="flex flex-col gap-2">
      <h2 id="tokens" className="section-label">Model tokens · today</h2>
      <p className="m-0"><span className="text-[28px] font-semibold tracking-tight">{short}</span>
        <span className="ml-1.5 text-muted">Groq free tier</span></p>
      <p className="m-0 text-xs text-muted">{tokens.toLocaleString("en-GB")} tokens across every run today (UTC).</p>
    </section>
  );
}

function Problems({ health }: { health: Health }) {
  const failed = health.failed_runs;
  return (
    <section aria-labelledby="problems" className="flex flex-col gap-2">
      <h2 id="problems" className="section-label">Runs with problems · 7 days</h2>
      <p className="m-0"><span className={cn("text-[28px] font-semibold tracking-tight", failed.length > 0 && "text-red")}>{failed.length}</span>
        <span className="ml-1.5 text-muted">failed {failed.length === 1 ? "run" : "runs"}</span></p>
      <ul className="m-0 flex list-none flex-col gap-1 p-0">
        {failed.slice(0, 3).map((run) => (
          <li key={run.id}>
            <Link to={`/scouts/${run.scout_id}?run=${run.id}`} className="font-medium">{run.role} · {run.location_label}</Link>{" "}
            <span className="text-muted">{run.error_message ?? run.error_code ?? "Failed"}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Sources() {
  const health = useHealth();
  const data = health.data;
  return (
    <div className="mx-auto flex max-w-[1124px] flex-col gap-7">
      <header>
        <h1 className="m-0 text-[22px] font-semibold tracking-tight">Sources and quota</h1>
        <p className="m-0 mt-0.5 text-muted">When a brief looks thin, check here first: a source may be down or a quota spent.</p>
      </header>
      {health.error && <p role="alert" className="text-red">{health.error.message}</p>}
      {!data ? <p className="text-muted">Loading…</p> : (
        <>
          <div className="grid gap-6 md:grid-cols-3">
            <Quota health={data} />
            <Tokens health={data} />
            <Problems health={data} />
          </div>
          <section aria-labelledby="health">
            <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="health" className="section-label">Sources · last 14 days</h2>
              <span className="text-xs text-muted">Each bar is a day of searches: navy all ok, sky some failed, red all failed, grey none</span>
            </div>
            <ul className="m-0 list-none p-0 sm:hidden">
              {PROVIDERS.map((provider) => {
                const rows = data.sources.filter((row) => row.source === provider.source);
                const state = today(rows);
                return (
                  <li key={provider.source} className="flex flex-col gap-1.5 border-b border-hairline py-3">
                    <span className="font-medium">{provider.label}</span>
                    <Strip days={data.days} source={provider.history} />
                    <span className={state.tone}>{state.text}</span>
                    <span className="text-xs text-muted">{provider.cost}</span>
                  </li>
                );
              })}
            </ul>
            <div className="hidden overflow-x-auto sm:block">
              <table className="w-full min-w-[600px] border-collapse text-left">
                <thead>
                  <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                    {["Source", "Health", "Today", "Cost"].map((name) => <th key={name} scope="col" className="px-3 py-2 font-semibold">{name}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {PROVIDERS.map((provider) => {
                    const rows = data.sources.filter((row) => row.source === provider.source);
                    const state = today(rows);
                    const failing = rows.filter((row) => row.last_error);
                    return (
                      <tr key={provider.source} className="border-b border-hairline align-top">
                        <td className="px-3 py-3">
                          <span className="block font-medium">{provider.label}</span>
                          <span className="text-xs text-muted">
                            {provider.history === "Employer boards" && rows.length > 0 ? `${rows.length} ${rows.length === 1 ? "employer" : "employers"} checked` : provider.note}
                          </span>
                        </td>
                        <td className="px-3 py-3"><Strip days={data.days} source={provider.history} /></td>
                        <td className="px-3 py-3">
                          <span className={state.tone}>{state.text}</span>
                          {failing.length > 0 && provider.history === "Employer boards" && (
                            <span className="block text-xs text-muted">
                              Down: {failing.slice(0, 3).map((row) => `${row.board} (${row.last_error})`).join(", ")}
                              {failing.length > 3 && ` and ${failing.length - 3} more`}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-3">{provider.cost}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="m-0 mt-2 text-xs text-muted">Bars for the three board providers count every employer-board search together.</p>
          </section>
        </>
      )}
    </div>
  );
}
