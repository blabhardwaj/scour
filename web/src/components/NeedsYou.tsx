import { useState } from "react";
import { useAnswer, type InboxItem } from "@/api/hooks";
import { PlacePicker, type Place } from "@/components/PlacePicker";
import { BUTTON } from "@/lib/ui";

function planLine(plan: Record<string, unknown> | null | undefined) {
  const titles = Array.isArray(plan?.titles) ? (plan.titles as string[]).join(", ") : "";
  const days = typeof plan?.window_days === "number" ? `last ${plan.window_days} days` : "";
  const web = plan?.web_search ? "web search on" : "company boards only";
  return `Plan: ${[titles, days, web].filter(Boolean).join(" · ")}.`;
}

export function NeedsYou({ item, onAnswered }: { item: InboxItem; onAnswered?: () => void }) {
  const pause = item.pause;
  const questions = pause?.questions ?? {};
  const [answers, setAnswers] = useState<Record<string, string>>(
    Object.fromEntries(Object.keys(questions).map((key) => [key, ""])));
  const [place, setPlace] = useState<Place>({ label: "", id: null });
  const answer = useAnswer();
  if (!pause) return null;
  const isPlan = pause.kind === "plan";
  const filled = isPlan || Object.keys(questions).every((key) => (key === "location" ? place.label : answers[key])?.trim());
  return (
    <form aria-label={`Needs you: ${item.scout.role}`}
          onSubmit={(event) => {
            event.preventDefault();
            const body = isPlan ? { pause_id: pause.id }
              : { pause_id: pause.id, answers: { ...answers, ...(questions.location ? { location: place.label } : {}) },
                  place_id: place.id };
            answer.mutate({ runId: item.run.id, body }, { onSuccess: onAnswered });
          }}
          className="flex flex-wrap items-center gap-3 rounded-[10px] bg-sky-tint px-4 py-3">
      <span className="section-label">Needs you</span>
      <span className="min-w-[240px] flex-1">
        <strong>{item.scout.role} · {item.scout.location_label}</strong>{" "}
        <span className="text-muted">
          {isPlan ? planLine(pause.plan) : Object.values(questions).join(" ")}
        </span>
      </span>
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
