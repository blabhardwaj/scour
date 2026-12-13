import { Link, useParams } from "react-router";
import { useRun, useRunEvents, useScout } from "@/api/hooks";
import { Trace } from "@/components/run/Trace";

export function RunTrace() {
  const { id = "" } = useParams();
  const run = useRun(id);
  const scout = useScout(run.data?.scout_id ?? "");
  const events = useRunEvents(id, run.data?.status);
  if (run.error) return <p role="alert" className="text-red">{run.error.message}</p>;
  if (!run.data) return <p className="text-muted">Loading…</p>;
  const name = scout.data ? `${scout.data.role} · ${scout.data.location_label}` : "Scout";
  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-5">
      <nav aria-label="Breadcrumb" className="text-muted">
        <Link to={`/scouts/${run.data.scout_id}?run=${id}`} className="text-muted">{name}</Link> / Run {run.data.number}
      </nav>
      <h1 className="m-0 text-[22px] font-semibold tracking-tight">
        Decision log <span className="font-normal text-muted">· {scout.data?.role ?? ""}, run {run.data.number}</span>
      </h1>
      <Trace runId={id} steps={events.steps} funnel={run.data.funnel} />
    </div>
  );
}
