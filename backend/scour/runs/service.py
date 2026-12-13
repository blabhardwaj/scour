from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
from threading import Event, Lock, Thread
from uuid import uuid4

from groq import APIConnectionError, APIStatusError
from langgraph.types import Command
from sqlalchemy import func, select

from scour.agent.graph import MAX_WEB_CALLS, WEB_MONTHLY_STOP, RunCancelled, groq_failure, require_model_key
from scour.agent.intake import Request
from scour.analysis.brief import markdown
from scour.db.models import Brief, Claim, Run, Scout, User
from scour.report import report_error
from scour.sources import JobsError
from scour.trace.recorder import TraceRecorder, web_searches_this_month

BRIEF_SCHEMA = 1
SCHEDULE_DAYS = 7
SCHEDULE_WEB_RESERVE = 40
ACTIVE = ("queued", "running", "needs_input")

log = logging.getLogger("scour.runs")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def snapshot(scout):
    return {"role": scout.role, "location": scout.location_label, "place_id": scout.place_id,
            "seniority": scout.seniority, "work_mode": scout.work_mode, "currency": scout.currency}


def config_for(run_id, recorder=None, **settings):
    return {"configurable": {"thread_id": run_id, **({"recorder": recorder} if recorder else {}), **settings}}


class RunService:
    def __init__(self, sessions, graph, workers=2, broker=None, webhooks=None):
        self.sessions = sessions
        self.broker = broker
        self.webhooks = webhooks
        self.graph = graph
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="scour-run")
        self.lock = Lock()
        self.cancels = {}
        self.stopping = Event()

    def create(self, scout_id, trigger="user", titles=None, overrides=None, drop_preference=None,
               from_suggestion=None, note=None):
        with self.sessions.begin() as session:
            scout = session.get(Scout, scout_id)
            approval = session.get(User, scout.owner).require_plan_approval
            number = (session.scalar(select(func.max(Run.number)).where(Run.scout_id == scout_id)) or 0) + 1
            run_id = str(uuid4())
            request = snapshot(scout) | ({drop_preference: None} if drop_preference else {})
            run = Run(id=run_id, scout_id=scout_id, number=number, status="queued", trigger=trigger,
                      request_snapshot={**request, "titles": titles, "require_plan_approval": approval,
                                        "overrides": overrides or {}, "dropped_preference": drop_preference,
                                        "from_suggestion": from_suggestion},
                      plan=None, graph_thread_id=run_id, created=now())
            session.add(run)
        if note:
            self.recorder(run_id).step("run.scheduled", note, actor="rule", reason=note)
        self.pool.submit(self.execute, run_id)
        return run

    def run_due(self, at=None):
        at = at or datetime.now(timezone.utc)
        cutoff = (at - timedelta(days=SCHEDULE_DAYS)).isoformat(timespec="milliseconds")
        with self.sessions() as session:
            scouts = session.scalars(select(Scout).where(Scout.schedule == "weekly", Scout.archived.is_(False))).all()
            due = []
            for scout in scouts:
                latest = session.scalar(select(Run).where(Run.scout_id == scout.id).order_by(Run.number.desc()).limit(1))
                if latest is None or (latest.status not in ACTIVE and latest.created <= cutoff):
                    due.append(scout.id)
        started = []
        for scout_id in due:
            left = WEB_MONTHLY_STOP - web_searches_this_month(self.sessions)
            save = left < SCHEDULE_WEB_RESERVE + MAX_WEB_CALLS
            note = ("Weekly run started by the schedule." + (
                f" Web search is off for this run: {left} searches are left this month and {SCHEDULE_WEB_RESERVE} "
                "are kept for runs you start yourself." if save else ""))
            started.append(self.create(scout_id, trigger="schedule", overrides={"web_search": False} if save else None,
                                       note=note).id)
        return started

    def start_scheduler(self, seconds):
        def loop():
            while not self.stopping.wait(seconds):
                try:
                    self.run_due()
                except Exception as error:
                    log.exception("Scheduler tick failed")
                    report_error(f"scour scheduler tick failed: {error!r}", error, "scour scheduler")
        Thread(target=loop, name="scour-schedule", daemon=True).start()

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
        if self.webhooks:
            try:
                self.webhooks.run_changed(run.id, run.status)
            except Exception as error:
                log.exception("Webhook dispatch failed for run %s", run.id)
                report_error(f"scour webhook dispatch failed for run {run.id}: {error!r}", error, "scour webhooks")

    def publish_step(self, run_id, record):
        if self.broker:
            self.broker.publish(run_id, {"type": "step", "step": record})

    def recorder(self, run_id):
        return TraceRecorder(self.sessions, run_id, self.publish_step)

    def config(self, run):
        with self.lock:
            cancel = self.cancels.setdefault(run.id, Event())
        settings = run.request_snapshot
        return config_for(run.graph_thread_id, self.recorder(run.id), cancel=cancel, titles=settings.get("titles"),
                          require_plan_approval=bool(settings.get("require_plan_approval")),
                          overrides=settings.get("overrides") or {})

    def execute(self, run_id):
        self.guarded(run_id, None)

    def guarded(self, run_id, resume):
        with self.sessions() as session:
            if session.get(Run, run_id).status in ("cancelled", "done", "failed"):
                return
        try:
            run = self.update(run_id, status="running", **({} if resume is not None else {"started": now()}))
            require_model_key()
            config = self.config(run)
            if resume is None:
                values = {key: run.request_snapshot.get(key) for key in Request.model_fields}
                start = {"request": Request.model_validate(values)}
            else:
                start = Command(resume=resume)
            try:
                self.graph.invoke(start, {**config, "max_concurrency": 3})
            except (APIConnectionError, APIStatusError) as error:
                raise groq_failure(error) from None
            self.advance(run_id, config)
        except RunCancelled:
            self.finish_cancelled(run_id)
        except JobsError as error:
            self.fail(run_id, str(error.status_code), str(error))
        except Exception as error:
            log.exception("Run %s failed", run_id)
            report_error(f"scour run {run_id} stopped with an internal error: {error!r}", error, "scour run worker")
            self.fail(run_id, "internal", "The run stopped because of an internal error.")
        finally:
            with self.lock:
                self.cancels.pop(run_id, None)

    def fail(self, run_id, code, message):
        self.recorder(run_id).step("run.finished", f"Run failed: {message}", status="error", reason=message,
                                   output={"status": "failed", "error_code": code})
        self.update(run_id, status="failed", finished=now(), error_code=code, error_message=message)

    def finish_cancelled(self, run_id):
        self.recorder(run_id).step("run.finished", "Run cancelled", actor="user", status="error",
                                   output={"status": "cancelled"})
        self.update(run_id, status="cancelled", finished=now())

    def advance(self, run_id, config):
        state = self.graph.get_state(config)
        if state.interrupts:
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
            session.merge(Brief(run_id=run_id, schema_version=BRIEF_SCHEMA,
                                brief=result.model_dump(mode="json", exclude={"brief": {"claims"}}),
                                markdown=markdown(result.brief, result.evidence) if result.brief else ""))
            for claim in result.brief.claims if result.brief else []:
                session.add(Claim(id=str(uuid4()), run_id=run_id, **claim.model_dump(mode="json")))
        self.announce(finished)

    def pause(self, run):
        state = self.graph.get_state(config_for(run.graph_thread_id))
        if not state.interrupts:
            return None
        found = state.interrupts[0]
        if isinstance(found.value, dict) and found.value.get("kind") == "plan":
            return {"id": found.id, "kind": "plan", "plan": found.value["plan"]}
        return {"id": found.id, "kind": "clarify", "questions": found.value}

    def answer(self, run_id, value):
        self.update(run_id, status="queued")
        self.pool.submit(self.guarded, run_id, value)

    def cancel(self, run_id):
        with self.sessions() as session:
            status = session.get(Run, run_id).status
        if status in ("queued", "needs_input"):
            self.finish_cancelled(run_id)
            return
        with self.lock:
            event = self.cancels.get(run_id)
        if event:
            event.set()

    def recover(self):
        with self.sessions.begin() as session:
            runs = session.scalars(select(Run).where(Run.status.in_(("queued", "running")))).all()
            fresh = []
            for run in runs:
                if self.graph.get_state(config_for(run.graph_thread_id)).interrupts:
                    run.status = "needs_input"
                elif run.status == "queued":
                    fresh.append(run.id)
                else:
                    run.status, run.finished = "failed", now()
                    run.error_code, run.error_message = "server_restarted", "The server restarted during this run."
        for run_id in fresh:
            self.pool.submit(self.execute, run_id)
        return fresh

    def shutdown(self):
        self.stopping.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
