import { Download } from "lucide-react";
import type { RunDetail, Step } from "@/api/hooks";
import { SieveBars } from "@/components/run/Live";
import { cn } from "@/lib/cn";
import { SECONDARY } from "@/lib/ui";

const BADGE: Record<string, [string, string]> = {
  model: ["Model", "bg-navy text-white"], rule: ["Rule", "bg-sky-tint text-sky-text"],
  system: ["Tool", "bg-sky-tint text-sky-text"], user: ["You", "bg-hover text-navy"],
};

function blocked(step: Step) {
  return step.status === "rejected" || step.status === "error";
}

function spend(step: Step) {
  const out = step.output as Record<string, unknown> | null;
  const parts = [];
  const tokens = (step.tokens_in ?? 0) + (step.tokens_out ?? 0);
  if (tokens) parts.push(`${tokens.toLocaleString("en-IN")} tokens`);
  if (step.web_searches) parts.push(`${step.web_searches} web search${step.web_searches > 1 ? "es" : ""}`);
  if (typeof out?.seconds === "number") parts.push(`${out.seconds} s`);
  return parts.join(" · ");
}

function StepCard({ step }: { step: Step }) {
  const [badge, colour] = step.status === "rejected" ? ["Blocked", "bg-red-tint text-red"]
    : step.status === "error" ? ["Failed", "bg-red-tint text-red"] : BADGE[step.actor] ?? [step.actor, "bg-hover text-muted"];
  const cost = spend(step);
  return (
    <div className={cn("rounded-lg border px-3 py-2.5", blocked(step) ? "border-red/40 bg-red-tint" : "border-hairline bg-white")}>
      <p className="m-0 flex items-start gap-2">
        <span className={cn("mt-0.5 shrink-0 rounded px-1.5 text-[10px] font-semibold uppercase tracking-wide", colour)}>{badge}</span>
        <span className={cn("font-medium", blocked(step) && "text-red")}>{step.title}</span>
      </p>
      {step.reason && !step.title.includes(step.reason) && <p className="m-0 mt-1 text-muted">{step.reason}</p>}
      {cost && <p className="m-0 mt-1 text-xs text-muted">{cost}</p>}
      {(step.input != null || step.output != null) && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-xs text-navy">Input and output</summary>
          <div className="mt-1.5 grid gap-2 sm:grid-cols-2">
            {(["input", "output"] as const).map((key) => step[key] != null && (
              <pre key={key} className="num m-0 max-h-64 overflow-auto rounded-md bg-hover p-2 text-[11px] whitespace-pre-wrap break-words">
                <span className="text-muted">{key}{"\n"}</span>{JSON.stringify(step[key], null, 2)}
              </pre>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}

type CallRow = { round: number; source: string; title: string; scope: string; ads: string; added: string; result: string; bad: boolean };

function callRows(steps: Step[]): CallRow[] {
  let round = 0;
  const rows: CallRow[] = [];
  for (const step of steps) {
    if (step.kind === "tool.proposed") round += step.title.startsWith(`Round ${round + 1}`) ? 1 : 0;
    if (step.kind !== "tool.called" && step.kind !== "tool.rejected") continue;
    const input = (step.input ?? {}) as Record<string, unknown>;
    const output = (step.output ?? {}) as Record<string, unknown>;
    const web = input.tool ? input.tool === "search_web_jobs" : "page" in input;
    rows.push({
      round: Math.max(round, 1), source: web ? "Google Jobs" : "Company boards", title: String(input.title ?? "—"),
      scope: web ? `Page ${input.page ?? 1}` : `${input.max_age_days ?? input.window_days ?? "—"} days`,
      ads: typeof output.returned === "number" ? String(output.returned) : "—",
      added: typeof output.new === "number" ? String(output.new) : "—",
      result: step.kind === "tool.rejected" ? `Blocked: ${step.reason?.replace(/^Rejected: /, "") ?? ""}`
        : step.status === "error" ? `Failed: ${step.reason ?? ""}`
        : web ? "1 search" : `${output.boards ?? 0} boards answered`,
      bad: step.status !== "ok",
    });
  }
  return rows;
}

export function Trace({ runId, steps, funnel }: { runId: string; steps: Step[]; funnel: RunDetail["funnel"] }) {
  const first = steps[0]?.started ? new Date(steps[0].started).getTime() : 0;
  const last = steps.reduce((most, step) => Math.max(most, new Date(step.finished ?? step.started ?? 0).getTime()), first);
  const tokens = steps.reduce((sum, step) => sum + (step.tokens_in ?? 0) + (step.tokens_out ?? 0), 0);
  const web = steps.reduce((sum, step) => sum + (step.web_searches ?? 0), 0);
  const rows = callRows(steps);
  const blockedCount = rows.filter((row) => row.bad).length;
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="m-0 text-muted">
          {Math.round((last - first) / 1000)} s · {steps.length} steps · {rows.length} tool calls
          {blockedCount ? `, ${blockedCount} blocked or failed` : ""} · {web} web searches · {tokens.toLocaleString("en-IN")} model tokens
        </p>
        <a className={SECONDARY} href={`/api/v1/runs/${runId}/steps`} download={`run-${runId}-trace.json`}>
          <Download size={13} aria-hidden="true" />Download JSON</a>
      </div>
      <section aria-labelledby="timeline">
        <h2 id="timeline" className="sr-only">Decision timeline</h2>
        <div className="mb-2 hidden grid-cols-[1fr_56px_1fr] lg:grid">
          <span className="section-label">Model decided</span><span />
          <span className="section-label text-sky-text">Rules, tools, you, or blocked</span>
        </div>
        <ol className="m-0 list-none p-0">
          {steps.map((step) => {
            const left = step.actor === "model" && !blocked(step);
            const at = step.started ? ((new Date(step.started).getTime() - first) / 1000).toFixed(1) : "";
            return (
              <li key={step.seq} className="grid grid-cols-[44px_1fr] gap-x-3 pb-3 lg:grid-cols-[1fr_56px_1fr]">
                <span className={cn("hidden lg:block", !left && "lg:invisible")}>{left && <StepCard step={step} />}</span>
                <span className="flex flex-col items-center gap-1 pt-1">
                  <span className="num text-[11px] text-muted">{at} s</span>
                  <span className={cn("size-2.5 rounded-full", blocked(step) ? "bg-red" : step.actor === "model" ? "bg-navy" : "bg-sky")} aria-hidden="true" />
                </span>
                <span className="lg:hidden"><StepCard step={step} /></span>
                <span className={cn("hidden lg:block", left && "lg:invisible")}>{!left && <StepCard step={step} />}</span>
              </li>
            );
          })}
        </ol>
      </section>
      {funnel && (
        <section aria-labelledby="funnel" className="max-w-[560px]">
          <h2 id="funnel" className="section-label mb-2">Sieve</h2>
          <SieveBars funnel={funnel} />
        </section>
      )}
      <section aria-labelledby="calls">
        <h2 id="calls" className="section-label mb-2">Tool calls</h2>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] border-collapse text-left">
            <thead>
              <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
                {["Round", "Source", "Title", "Window", "Ads", "New", "Result"].map((name) =>
                  <th key={name} scope="col" className="px-2.5 py-2 font-semibold">{name}</th>)}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index} className="border-b border-hairline">
                  <td className="num px-2.5 py-2">{row.round}</td>
                  <td className="px-2.5 py-2">{row.source}</td>
                  <td className="px-2.5 py-2">{row.title}</td>
                  <td className="px-2.5 py-2">{row.scope}</td>
                  <td className="num px-2.5 py-2">{row.ads}</td>
                  <td className="num px-2.5 py-2">{row.added}</td>
                  <td className={cn("px-2.5 py-2", row.bad ? "text-red" : "text-muted")}>{row.result}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
