import asyncio
import json
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request as HTTPRequest
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from scour.agent.intake import Request
from scour.api.auth import session_user
from scour.db.models import Brief, Posting, Run, Scout, Step, User
from scour.runs.service import now

router = APIRouter(prefix="/api/v1")


class ScoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(min_length=1, max_length=120)
    location_label: str = Field(min_length=1, max_length=120)
    place_id: str | None = Field(default=None, max_length=12)
    seniority: Request.model_fields["seniority"].annotation = None
    work_mode: Request.model_fields["work_mode"].annotation = None
    currency: Request.model_fields["currency"].annotation = None
    run: bool = True


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: list[str] | None = Field(default=None, max_length=6)


def run_out(run):
    return {"id": run.id, "scout_id": run.scout_id, "number": run.number, "status": run.status,
            "trigger": run.trigger, "plan": run.plan, "created": run.created, "started": run.started,
            "finished": run.finished, "error_code": run.error_code, "error_message": run.error_message}


def scout_out(scout):
    return {"id": scout.id, "role": scout.role, "location_label": scout.location_label, "place_id": scout.place_id,
            "seniority": scout.seniority, "work_mode": scout.work_mode, "currency": scout.currency,
            "archived": scout.archived, "schedule": scout.schedule, "created": scout.created, "updated": scout.updated}


def owned_scout(session, scout_id, user):
    scout = session.get(Scout, scout_id)
    if scout is None or scout.owner != user["id"]:
        raise HTTPException(404, "Scout not found.")
    return scout


def owned_run(session, run_id, user):
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found.")
    owned_scout(session, run.scout_id, user)
    return run


@router.post("/scouts", status_code=201)
def create_scout(payload: ScoutIn, request: HTTPRequest, user=Depends(session_user)):
    stamp = now()
    with request.app.state.sessions.begin() as session:
        scout = Scout(id=str(uuid4()), owner=user["id"], created=stamp, updated=stamp,
                      **payload.model_dump(exclude={"run"}))
        session.add(scout)
    run = request.app.state.runs.create(scout.id) if payload.run else None
    return {"scout": scout_out(scout), "run": run_out(run) if run else None}


@router.post("/scouts/{scout_id}/runs", status_code=202)
def create_run(scout_id: str, request: HTTPRequest, payload: RunIn | None = None, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        scout = owned_scout(session, scout_id, user)
        if scout.archived:
            raise HTTPException(409, "Restore this scout before running it.")
    return run_out(request.app.state.runs.create(scout_id, titles=payload.titles if payload else None))


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        run = owned_run(session, run_id, user)
        brief = session.get(Brief, run_id)
        applied = session.scalar(select(Step).where(Step.run_id == run_id, Step.kind == "filter.applied")
                                 .order_by(Step.seq.desc()).limit(1))
        pause = request.app.state.runs.pause(run) if run.status == "needs_input" else None
        return {**run_out(run), "brief": brief.brief if brief else None, "pause": pause,
                "funnel": (applied.output or {}).get("funnel") if applied else None}


@router.get("/scouts/{scout_id}/runs")
def list_runs(scout_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        owned_scout(session, scout_id, user)
        runs = session.scalars(select(Run).where(Run.scout_id == scout_id).order_by(Run.number.desc())).all()
        return [run_out(run) for run in runs]


@router.get("/runs/{run_id}/steps")
def list_steps(run_id: str, request: HTTPRequest, after: int = 0, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        owned_run(session, run_id, user)
        steps = session.scalars(select(Step).where(Step.run_id == run_id, Step.seq > after).order_by(Step.seq)).all()
        return [step_out(step) for step in steps]


def step_out(step):
    return {key: getattr(step, key) for key in ("seq", "parent_seq", "kind", "title", "actor", "status", "started",
                                                 "finished", "input", "output", "reason", "tokens_in", "tokens_out",
                                                 "web_searches")}


POSTING_FIELDS = ("id", "provider_id", "source", "via", "url", "title", "company", "location", "created",
                  "date_estimated", "undated", "pay", "work_mode", "seniority", "fate", "fate_reason", "duplicate_of",
                  "found_by_step")


@router.get("/runs/{run_id}/postings")
def list_postings(run_id: str, request: HTTPRequest, fate: str | None = None, source: str | None = None,
                  q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                  user=Depends(session_user)):
    with request.app.state.sessions() as session:
        owned_run(session, run_id, user)
        query = select(Posting).where(Posting.run_id == run_id)
        if fate:
            query = query.where(Posting.fate == fate)
        if source:
            query = query.where(Posting.source == source)
        if q:
            pattern = f"%{q[:80]}%"
            query = query.where(Posting.title.ilike(pattern) | Posting.company.ilike(pattern))
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.scalars(query.order_by(Posting.fate != "kept", Posting.created.desc(), Posting.id)
                               .limit(limit).offset(offset)).all()
        return {"total": total, "items": [{key: getattr(row, key) for key in POSTING_FIELDS} for row in rows]}


LIVE = {"queued", "running"}
HEARTBEAT_SECONDS = 15


def sse(event, data, event_id=None):
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def status_of(session, run_id):
    run = session.get(Run, run_id)
    session.expire(run)
    return {"type": "status", "status": run.status, "error_code": run.error_code, "error_message": run.error_message}


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, request: HTTPRequest, after: int = 0,
                     last_event_id: str | None = Header(default=None), user=Depends(session_user)):
    sessions, broker = request.app.state.sessions, request.app.state.broker
    with sessions() as session:
        owned_run(session, run_id, user)
    start = int(last_event_id) if last_event_id and last_event_id.isdigit() else after

    async def stream():
        queue = broker.subscribe(run_id)
        sent = start
        try:
            with sessions() as session:
                steps = session.scalars(select(Step).where(Step.run_id == run_id, Step.seq > sent)
                                        .order_by(Step.seq)).all()
                for step in steps:
                    sent = step.seq
                    yield sse("step", step_out(step), step.seq)
                status = status_of(session, run_id)
            while status["status"] in LIVE:
                try:
                    event = await asyncio.wait_for(queue.get(), HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        return
                    yield ": ping\n\n"
                    with sessions() as session:
                        status = status_of(session, run_id)
                    continue
                if event["type"] == "step":
                    if event["step"]["seq"] > sent:
                        sent = event["step"]["seq"]
                        yield sse("step", event["step"], sent)
                else:
                    status = event
            with sessions() as session:
                for step in session.scalars(select(Step).where(Step.run_id == run_id, Step.seq > sent)
                                            .order_by(Step.seq)).all():
                    sent = step.seq
                    yield sse("step", step_out(step), step.seq)
            yield sse("run.status", {key: status[key] for key in ("status", "error_code", "error_message")})
        finally:
            broker.unsubscribe(run_id, queue)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class MeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    require_plan_approval: bool


class AnswersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pause_id: str = Field(max_length=100)
    answers: dict[str, str] = Field(default_factory=dict)
    place_id: str | None = Field(default=None, max_length=12)
    titles: list[str] | None = Field(default=None, max_length=6)


def me_out(user):
    return {"id": user.id, "name": user.name, "email": user.email,
            "require_plan_approval": user.require_plan_approval}


@router.get("/me")
def get_me(request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        return me_out(session.get(User, user["id"]))


@router.patch("/me")
def patch_me(payload: MeIn, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions.begin() as session:
        account = session.get(User, user["id"])
        account.require_plan_approval = payload.require_plan_approval
        return me_out(account)


@router.post("/runs/{run_id}/answers", status_code=202)
def answer_run(run_id: str, payload: AnswersIn, request: HTTPRequest, user=Depends(session_user)):
    runs = request.app.state.runs
    with request.app.state.sessions.begin() as session:
        run = owned_run(session, run_id, user)
        pause = runs.pause(run) if run.status == "needs_input" else None
        if pause is None or pause["id"] != payload.pause_id:
            raise HTTPException(409, "This run is not waiting for that answer.")
        if pause["kind"] == "plan":
            value = {"approved": True, "titles": payload.titles, "by": "user"}
        else:
            answers = {key: " ".join(payload.answers.get(key, "").split())[:120] for key in pause["questions"]}
            if not all(answers.values()):
                raise HTTPException(422, "Answer every question.")
            value = {**answers, "place_id": payload.place_id}
            scout = session.get(Scout, run.scout_id)
            if "role" in answers:
                scout.role = answers["role"]
            if "location" in answers:
                scout.location_label, scout.place_id = answers["location"], payload.place_id
            scout.updated = now()
    runs.answer(run_id, value)
    return {"id": run_id, "status": "queued"}


@router.post("/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        run = owned_run(session, run_id, user)
        if run.status not in ("queued", "running", "needs_input"):
            raise HTTPException(409, "This run has already ended.")
    request.app.state.runs.cancel(run_id)
    return {"id": run_id, "status": "cancelling"}
