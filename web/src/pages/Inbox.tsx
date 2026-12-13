import { useState } from "react";
import { Link } from "react-router";
import { useInbox } from "@/api/hooks";
import { NeedsYou } from "@/components/NeedsYou";
import { relativeTime } from "@/lib/format";

export function Inbox() {
  const inbox = useInbox();
  const [answered, setAnswered] = useState<{ scoutId: string; role: string }[]>([]);
  const items = inbox.data ?? [];
  return (
    <div className="mx-auto flex max-w-[1124px] flex-col gap-5">
      <header>
        <h1 className="m-0 text-[22px] font-semibold tracking-tight">Inbox</h1>
        <p className="m-0 mt-0.5 text-muted">Runs that are paused and waiting for you. Answer here and the run carries on.</p>
      </header>
      {answered.map((item) => (
        <p key={item.scoutId} role="status" className="m-0 rounded-lg border border-hairline px-3 py-2">
          Answered. {item.role} is running again. <Link to={`/scouts/${item.scoutId}`}>Watch it run</Link>
        </p>
      ))}
      {inbox.error && <p role="alert" className="text-red">{inbox.error.message}</p>}
      {inbox.isPending ? <p className="text-muted">Loading…</p> : items.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line p-6 text-center text-muted">Nothing is waiting for you.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {items.map((item) => (
            <li key={item.pause?.id ?? item.run.id} className="flex flex-col gap-1.5">
              <span className="text-xs text-muted">
                {item.pause?.kind === "plan" ? "Plan to review" : "Questions"} · run {item.run.number} ·
                paused {relativeTime(item.run.started ?? item.run.created).toLowerCase()} ·{" "}
                <Link to={`/scouts/${item.scout.id}`}>open the scout</Link>
              </span>
              <NeedsYou item={item} detailed
                        onAnswered={() => setAnswered((list) => [...list, { scoutId: item.scout.id, role: item.scout.role }])} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
