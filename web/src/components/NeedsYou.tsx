import { useState } from "react";
import { X } from "lucide-react";
import { useAnswer, type InboxItem } from "@/api/hooks";
import { PlacePicker, type Place } from "@/components/PlacePicker";
import { BUTTON } from "@/lib/ui";

function planLine(plan: Record<string, unknown> | null | undefined) {
  const titles = Array.isArray(plan?.titles) ? (plan.titles as string[]).join(", ") : "";
  const days = typeof plan?.window_days === "number" ? `last ${plan.window_days} days` : "";
  const web = plan?.web_search ? "web search on" : "company boards only";
  return `Plan: ${[titles, days, web].filter(Boolean).join(" · ")}.`;
}

const TITLE_LIMIT = 4;

export function NeedsYou({ item, onAnswered, detailed = false }: { item: InboxItem; onAnswered?: () => void; detailed?: boolean }) {
  const pause = item.pause;
  const questions = pause?.questions ?? {};
  const planned = Array.isArray(pause?.plan?.titles) ? (pause.plan.titles as string[]) : [];
  const [titles, setTitles] = useState(planned);
  const [extra, setExtra] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>(
    Object.fromEntries(Object.keys(questions).map((key) => [key, ""])));
  const [place, setPlace] = useState<Place>({ label: "", id: null });
  const answer = useAnswer();
  if (!pause) return null;
  const isPlan = pause.kind === "plan";
  const filled = isPlan ? titles.length > 0 : Object.keys(questions).every((key) => (key === "location" ? place.label : answers[key])?.trim());
  return (
    <form aria-label={`Needs you: ${item.scout.role}`}
          onSubmit={(event) => {
            event.preventDefault();
            const changed = titles.join("|") !== planned.join("|");
            const body = isPlan ? { pause_id: pause.id, ...(changed && titles.length ? { titles } : {}) }
              : { pause_id: pause.id, answers: { ...answers, ...(questions.location ? { location: place.label } : {}) },
                  place_id: place.id };
            answer.mutate({ runId: item.run.id, body }, { onSuccess: onAnswered });
          }}
          className="flex flex-wrap items-center gap-3 rounded-[10px] bg-sky-tint px-4 py-3">
      <span className="section-label">Needs you</span>
      <span className="min-w-[240px] flex-1">
        <strong>{item.scout.role} · {item.scout.location_label}</strong>{" "}
        <span className="text-muted">
          {isPlan ? (detailed ? planLine({ ...pause.plan, titles: [] }) : planLine(pause.plan)) : Object.values(questions).join(" ")}
        </span>
      </span>
      {isPlan && detailed && (
        <div className="flex w-full flex-wrap items-center gap-2">
          <span className="text-xs text-muted">Titles to search ({titles.length} of {TITLE_LIMIT}):</span>
          {titles.map((title) => (
            <span key={title} className="inline-flex h-7 items-center gap-1 rounded-full border border-line bg-white pl-3 pr-1">
              {title}
              <button type="button" aria-label={`Remove ${title}`} disabled={titles.length === 1}
                      onClick={() => setTitles(titles.filter((item) => item !== title))}
                      className="grid size-5 place-items-center rounded-full hover:bg-hover disabled:opacity-40"><X size={12} /></button>
            </span>
          ))}
          {titles.length < TITLE_LIMIT && (
            <input aria-label="Add a title" placeholder="Add a title, then Enter" value={extra} maxLength={60}
                   onChange={(event) => setExtra(event.target.value)}
                   onKeyDown={(event) => {
                     if (event.key !== "Enter") return;
                     event.preventDefault();
                     const title = extra.trim();
                     if (title && !titles.some((item) => item.toLowerCase() === title.toLowerCase())) setTitles([...titles, title]);
                     setExtra("");
                   }}
                   className="h-7 w-52 rounded-full border border-line bg-white px-3 outline-none focus:border-sky-text" />
          )}
        </div>
      )}
      {Object.entries(questions).map(([key, question]) => key === "location"
        ? <PlacePicker key={key} label={question} value={place} onChange={setPlace} className="w-full sm:w-56" />
        : <input key={key} aria-label={question} placeholder="Your answer" value={answers[key] ?? ""} maxLength={120}
                 onChange={(event) => setAnswers({ ...answers, [key]: event.target.value })}
                 className="h-9 w-full rounded-lg border border-line bg-white px-3 outline-none focus:border-sky-text sm:w-56" />)}
      <button type="submit" className={BUTTON} disabled={answer.isPending || !filled}>
        {isPlan ? "Approve and run" : "Answer and run"}
      </button>
      {answer.error && <p role="alert" className="m-0 w-full text-red">{answer.error.message}</p>}
    </form>
  );
}
