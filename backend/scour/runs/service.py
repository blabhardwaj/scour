from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging
from uuid import uuid4

from sqlalchemy import func, select

from scour.agent.graph import require_model_key, run_search
from scour.agent.intake import Request
from scour.analysis.brief import markdown
from scour.db.models import Brief, Run, Scout
from scour.report import report_error
from scour.sources import JobsError
from scour.trace.recorder import TraceRecorder

log = logging.getLogger("scour.runs")
REQUEST_FIELDS = ("role", "location_label", "place_id", "seniority", "work_mode", "currency")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def snapshot(scout):
    return {"role": scout.role, "location": scout.location_label, "place_id": scout.place_id,
            "seniority": scout.seniority, "work_mode": scout.work_mode, "currency": scout.currency}


def config_for(run_id, recorder=None):
    return {"configurable": {"thread_id": run_id, **({"recorder": recorder} if recorder else {})}}


class RunService:
    def __init__(self, sessions, graph, workers=2, broker=None):
        self.sessions = sessions
        self.broker = broker
        self.graph = graph
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="scour-run")

    def create(self, scout_id, trigger="user", titles=None):
        with self.sessions.begin() as session:
            scout = session.get(Scout, scout_id)
            number = (session.scalar(select(func.max(Run.number)).where(Run.scout_id == scout_id)) or 0) + 1
            run_id = str(uuid4())
            run = Run(id=run_id, scout_id=scout_id, number=number, status="queued", trigger=trigger,
                      request_snapshot={**snapshot(scout), "titles": titles}, plan=None, graph_thread_id=run_id,
                      created=now())
            session.add(run)
        self.pool.submit(self.execute, run_id)
        return run

    def update(self, run_id, **values):
        with self.sessions.begin() as session:
            run = session.get(Run, run_id)
            for key, value in values.items():
                setattr(run, key, value)
        if "status" in values:
            self.announce(run)
        return run

    def announce(self, run):
        if self.broker:
            self.broker.publish(run.id, {"type": "status", "status": run.status, "error_code": run.error_code,
                                         "error_message": run.error_message})

    def publish_step(self, run_id, record):
        if self.broker:
            self.broker.publish(run_id, {"type": "step", "step": record})

    def execute(self, run_id):
        try:
            run = self.update(run_id, status="running", started=now())
            require_model_key()
            values = {key: value for key, value in run.request_snapshot.items() if key != "titles"}
            config = config_for(run.graph_thread_id, self.recorder(run_id))
            self.graph.invoke({"request": Request.model_validate(values)}, {**config, "max_concurrency": 3})
            self.advance(run_id, config, run.request_snapshot.get("titles"))
        except JobsError as error:
            self.fail(run_id, str(error.status_code), str(error))
        except Exception as error:
            log.exception("Run %s failed", run_id)
            report_error(f"scour run {run_id} stopped with an internal error: {error!r}", error, "scour run worker")
            self.fail(run_id, "internal", "The run stopped because of an internal error.")

    def recorder(self, run_id):
        return TraceRecorder(self.sessions, run_id, self.publish_step)

    def fail(self, run_id, code, message):
        self.recorder(run_id).step("run.finished", f"Run failed: {message}", status="error", reason=message,
                                   output={"status": "failed", "error_code": code})
        self.update(run_id, status="failed", finished=now(), error_code=code, error_message=message)

    def advance(self, run_id, config, titles=None):
        state = self.graph.get_state(config)
        kinds = [pause.value.get("kind") if isinstance(pause.value, dict) else None for pause in state.interrupts]
        if "plan" in kinds:
            run_search(self.graph, config, titles, approved_by="rule")
            state = self.graph.get_state(config)
        elif state.interrupts:
            self.update(run_id, status="needs_input")
            return
        if state.values.get("status") == "edit":
            self.fail(run_id, "unclear_request",
                      "The request is still unclear after two rounds of questions. Edit it and run again.")
            return
        result = state.values["result"]
        config["configurable"]["recorder"].step("run.finished", f"Run finished: {result.matched} ads in the brief",
                                                output={"status": "done", "matched": result.matched})
        with self.sessions.begin() as session:
            run = session.get(Run, run_id)
            run.plan = result.plan.model_dump(mode="json")
            run.status, run.finished = "done", now()
            finished = run
            session.merge(Brief(run_id=run_id, schema_version=0, brief=result.model_dump(mode="json"),
                                markdown=markdown(result.brief, result.evidence) if result.brief else ""))
        self.announce(finished)

    def recover(self):
        with self.sessions.begin() as session:
            runs = session.scalars(select(Run).where(Run.status.in_(("queued", "running")))).all()
            queued = [run.id for run in runs if run.status == "queued"]
            for run in runs:
                if run.status != "running":
                    continue
                if self.graph.get_state(config_for(run.graph_thread_id)).interrupts:
                    run.status = "needs_input"
                else:
                    run.status, run.finished = "failed", now()
                    run.error_code, run.error_message = "server_restarted", "The server restarted during this run."
        for run_id in queued:
            self.pool.submit(self.execute, run_id)
        return queued

    def shutdown(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
