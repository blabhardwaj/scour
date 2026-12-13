import { cn } from "@/lib/cn";

type Mark = "model" | "rule" | "user" | "blocked";

const COLOURS: Record<Mark, string> = { model: "bg-navy", rule: "bg-sky", user: "bg-sky-text", blocked: "bg-red" };
export const RIBBON_LEGEND: [Mark, string][] = [["model", "Model decided"], ["rule", "Rule decided"],
  ["user", "You decided"], ["blocked", "Blocked call"]];

function spans(marks: Mark[]) {
  const out: [Mark, number][] = [];
  for (const mark of marks) {
    const last = out[out.length - 1];
    if (last && last[0] === mark) last[1] += 1;
    else out.push([mark, 1]);
  }
  return out;
}

export function RunRibbon({ marks, active }: { marks: Mark[]; active: boolean }) {
  const filler = active ? Math.max(2, 12 - marks.length) : 0;
  return (
    <span aria-hidden="true" className="flex h-1.5 w-[120px] gap-px">
      {spans(marks).map(([mark, count], index) =>
        <span key={index} className={cn("rounded-[1px]", COLOURS[mark])} style={{ flex: count }} />)}
      {filler > 0 && <span className="rounded-[1px] bg-hairline" style={{ flex: filler }} />}
    </span>
  );
}

export function RibbonKey({ mark }: { mark: Mark }) {
  return <span className={cn("inline-block h-1.5 w-3.5 rounded-sm", COLOURS[mark])} />;
}
