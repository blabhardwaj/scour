import asyncio
import json
import secrets
from typing import Any, Literal
from uuid import uuid4

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request as HTTPRequest, Response
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from scour.agent.graph import WEB_MONTHLY_STOP
from scour.agent.intake import Request
from scour.places import suggest
from scour.analysis.changes import Changes, changes
from scour.analysis.suggestions import SuggestionKey
from scour.api.auth import Login, Registration, login_account, logout_account, register_account, session_user
from scour.db.models import RUN_STATUSES, Brief, Claim, Posting, Run, Scout, SourceStatus, Step, Usage, User, Webhook
from scour.runs.service import now
from scour.trace.recorder import web_searches_this_month
from scour.webhooks import EVENTS, check_url

router = APIRouter(prefix="/api/v1")


class ScoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: str = Field(min_length=1, max_length=120)
    location_label: str = Field(min_length=1, max_length=120)
    place_id: str | None = Field(default=None, max_length=12)
    seniority: Request.model_fields["seniority"].annotation = None
    work_mode: Request.model_fields["work_mode"].annotation = None
    currency: Request.model_fields["currency"].annotation = None
    schedule: Literal["weekly"] | None = None
    run: bool = True


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: list[str] | None = Field(default=None, max_length=6)
    window_days: int | None = Field(default=None, ge=7, le=90)
    web_search: bool | None = None
    drop_preference: Literal["seniority", "work_mode"] | None = None
    from_suggestion: SuggestionKey | None = None


class ScoutOut(BaseModel):
    id: str
    role: str
    location_label: str
    place_id: str | None
    seniority: str | None
    work_mode: str | None
    currency: str | None
    archived: bool
    schedule: str | None
    created: str
    updated: str


class PayBandOut(BaseModel):
    currency: str
    interval: str
    count: int
    median: float
    lower: float
    upper: float
    confidence: str
    evidence: list[int]


class RunSummaryOut(BaseModel):
    id: str
    number: int
    status: str
    needs_input: bool
    outlook: str | None
    outlook_confidence: str | None
    ads: int | None
    pay_band: PayBandOut | None
    pay_reported: int | None
    last_run: str
    started: str | None
    finished: str | None


class ScoutListItem(ScoutOut):
    latest_run: RunSummaryOut | None
    ribbon: list[Literal["model", "rule", "user", "blocked"]]
    history: list[int]


class RunOut(BaseModel):
    id: str
    scout_id: str
    number: int
    status: str
    trigger: str
    plan: dict[str, Any] | None
    created: str
    started: str | None
    finished: str | None
    error_code: str | None
    error_message: str | None


class ScoutRunOut(RunOut):
    summary: RunSummaryOut


class RunListItem(ScoutRunOut):
    role: str
    location_label: str
    tokens: int
    web_searches: int
    steps: int


class ScoutDetail(ScoutOut):
    runs: list[ScoutRunOut]


class StepOut(BaseModel):
    seq: int
    parent_seq: int | None
    kind: str
    title: str
    actor: str
    status: str
    started: str | None
    finished: str | None
    input: Any = None
    output: Any = None
    reason: str | None
    tokens_in: int | None
    tokens_out: int | None
    web_searches: int | None


class PostingOut(BaseModel):
    id: str
    provider_id: str
    source: str
    via: str | None
    url: str | None
    title: str
    title_group: str | None
    company: str | None
    location: str | None
    created: str | None
    date_estimated: bool
    undated: bool
    pay: dict[str, Any] | None
    work_mode: str | None
    seniority: str | None
    fate: str
    fate_reason: str | None
    duplicate_of: str | None
    found_by_step: int | None


class PostingsPage(BaseModel):
    total: int
    items: list[PostingOut]


class FunnelStage(BaseModel):
    stage: str
    count: int


class ClaimOut(BaseModel):
    label: str
    value: Any = None
    unit: str | None
    numerator: float | None
    denominator: float | None
    formula: str | None
    confidence: str
    confidence_reason: str | None
    caveats: list[str]
    posting_ids: list[str]


class SuggestionOut(BaseModel):
    key: SuggestionKey
    text: str
    action: dict[str, Any] | None


class RunDetail(RunOut):
    brief: dict[str, Any] | None
    pause: "PauseOut | None"
    claims: dict[str, ClaimOut]
    suggestions: list[SuggestionOut]
    funnel: list[FunnelStage] | None
    changes: Changes | None


class CompareSide(BaseModel):
    run: RunOut
    scout: ScoutOut
    summary: RunSummaryOut
    claims: dict[str, ClaimOut]


class CompareRow(BaseModel):
    key: str
    a: ClaimOut | None
    b: ClaimOut | None


class CompareOut(BaseModel):
    a: CompareSide
    b: CompareSide
    rows: list[CompareRow]


class ScoutCreated(BaseModel):
    scout: ScoutOut
    run: RunOut | None


class PauseOut(BaseModel):
    id: str
    kind: Literal["clarify", "plan"]
    questions: dict[str, str] | None = None
    plan: dict[str, Any] | None = None


RunDetail.model_rebuild()


class InboxItem(BaseModel):
    run: RunOut
    scout: ScoutOut
    pause: PauseOut | None


class SourceOut(BaseModel):
    source: str
    board: str
    last_ok: str | None
    last_error: str | None
    last_checked: str


class FailedRunOut(RunOut):
    role: str
    location_label: str


class SourceDay(BaseModel):
    source: Literal["Employer boards", "Google Jobs"]
    day: str
    ok: int
    failed: int


class HealthOut(BaseModel):
    sources: list[SourceOut]
    days: list[SourceDay]
    serpapi_searches_this_month: int
    serpapi_monthly_limit: int
    groq_tokens_today: int
    failed_runs: list[FailedRunOut]


class PlaceOut(BaseModel):
    id: str
    label: str
    kind: str


class MeOut(BaseModel):
    id: str
    name: str
    email: str
    require_plan_approval: bool


class SignedIn(BaseModel):
    id: str
    name: str
    email: str


class SignedOut(BaseModel):
    signed_out: bool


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


@router.post("/auth/register", status_code=201, response_model=SignedIn)
def register(payload: Registration, request: HTTPRequest, response: Response):
    return register_account(payload, request, response)


@router.post("/auth/login", response_model=SignedIn)
def login(payload: Login, request: HTTPRequest, response: Response):
    return login_account(payload, request, response)


@router.post("/auth/logout", response_model=SignedOut)
def logout(request: HTTPRequest, response: Response):
    return logout_account(request, response)


class ScoutPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: str | None = Field(default=None, min_length=1, max_length=120)
    location_label: str | None = Field(default=None, min_length=1, max_length=120)
    place_id: str | None = Field(default=None, max_length=12)
    seniority: Request.model_fields["seniority"].annotation = None
    work_mode: Request.model_fields["work_mode"].annotation = None
    currency: Request.model_fields["currency"].annotation = None
    schedule: Literal["weekly"] | None = None
    archived: bool | None = None


def latest_runs(session, scout_ids):
    newest = (select(Run.scout_id, func.max(Run.number).label("number"))
              .where(Run.scout_id.in_(scout_ids)).group_by(Run.scout_id).subquery())
    rows = session.execute(select(Run, Brief).join(newest, (Run.scout_id == newest.c.scout_id)
                                                   & (Run.number == newest.c.number))
                           .outerjoin(Brief, Brief.run_id == Run.id)).all()
    return {run.scout_id: run_summary(run, brief) for run, brief in rows}


def run_summary(run, brief):
    found = ((brief.brief if brief else None) or {}).get("brief") or {}
    return {"id": run.id, "number": run.number, "status": run.status, "needs_input": run.status == "needs_input",
            "outlook": found.get("hiring_outlook"), "outlook_confidence": found.get("outlook_confidence"),
            "ads": found.get("matched_postings"), "pay_band": found.get("pay_band"),
            "pay_reported": found.get("pay_reported"), "last_run": run.finished or run.started or run.created,
            "started": run.started, "finished": run.finished}


RIBBON_LIMIT = 24
HISTORY_LIMIT = 8


def ribbons(session, run_ids):
    found = {run_id: [] for run_id in run_ids}
    rows = session.execute(select(Step.run_id, Step.actor, Step.status).where(Step.run_id.in_(run_ids))
                           .order_by(Step.run_id, Step.seq)).all()
    for run_id, actor, status in rows:
        if status == "rejected":
            found[run_id].append("blocked")
        elif actor in ("model", "rule", "user"):
            found[run_id].append(actor)
    return {run_id: marks[-RIBBON_LIMIT:] for run_id, marks in found.items()}


def histories(session, scout_ids):
    found = {scout_id: [] for scout_id in scout_ids}
    rows = session.execute(select(Run.scout_id, Brief.brief).join(Brief, Brief.run_id == Run.id)
                           .where(Run.scout_id.in_(scout_ids), Run.status == "done").order_by(Run.number)).all()
    for scout_id, brief in rows:
        ads = ((brief or {}).get("brief") or {}).get("matched_postings")
        if isinstance(ads, int):
            found[scout_id].append(ads)
    return {scout_id: ads[-HISTORY_LIMIT:] for scout_id, ads in found.items()}


@router.get("/scouts", response_model=list[ScoutListItem])
def list_scouts(request: HTTPRequest, status: str | None = None, q: str | None = None, user=Depends(session_user)):
    if status and status not in RUN_STATUSES + ("archived",):
        raise HTTPException(422, "Unknown status.")
    with request.app.state.sessions() as session:
        query = select(Scout).where(Scout.owner == user["id"], Scout.archived.is_(status == "archived"))
        if q:
            pattern = f"%{q[:80]}%"
            query = query.where(Scout.role.ilike(pattern) | Scout.location_label.ilike(pattern))
        scouts = session.scalars(query.order_by(Scout.updated.desc())).all()
        latest = latest_runs(session, [scout.id for scout in scouts])
        marks = ribbons(session, [summary["id"] for summary in latest.values()])
        history = histories(session, [scout.id for scout in scouts])
    items = [{**scout_out(scout), "latest_run": latest.get(scout.id),
              "ribbon": marks.get((latest.get(scout.id) or {}).get("id"), []), "history": history[scout.id]}
             for scout in scouts]
    if status and status != "archived":
        items = [item for item in items if (item["latest_run"] or {}).get("status") == status]
    return items


@router.get("/scouts/{scout_id}", response_model=ScoutDetail)
def get_scout(scout_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        scout = owned_scout(session, scout_id, user)
        rows = session.execute(select(Run, Brief).outerjoin(Brief, Brief.run_id == Run.id)
                               .where(Run.scout_id == scout_id).order_by(Run.number.desc())).all()
        return {**scout_out(scout), "runs": [{**run_out(run), "summary": run_summary(run, brief)}
                                             for run, brief in rows]}


def check_request(scout):
    try:
        Request(role=scout.role, location=scout.location_label, place_id=scout.place_id, seniority=scout.seniority,
                work_mode=scout.work_mode, currency=scout.currency)
    except ValidationError as error:
        raise HTTPException(422, error.errors()[0]["msg"].removeprefix("Value error, ")) from None


@router.patch("/scouts/{scout_id}")
def patch_scout(scout_id: str, payload: ScoutPatch, request: HTTPRequest, user=Depends(session_user)):
    changes = payload.model_dump(exclude_unset=True)
    for key in ("role", "location_label", "archived"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, f"{key} cannot be empty.")
    with request.app.state.sessions.begin() as session:
        scout = owned_scout(session, scout_id, user)
        if "location_label" in changes and "place_id" not in changes:
            changes["place_id"] = None
        for key, value in changes.items():
            setattr(scout, key, value)
        check_request(scout)
        scout.updated = now()
        return scout_out(scout)


@router.get("/places", response_model=list[PlaceOut])
def places(q: str = Query(min_length=1, max_length=120), user=Depends(session_user)):
    return suggest(q)


@router.post("/scouts", status_code=201, response_model=ScoutCreated)
def create_scout(payload: ScoutIn, request: HTTPRequest, user=Depends(session_user)):
    stamp = now()
    with request.app.state.sessions.begin() as session:
        scout = Scout(id=str(uuid4()), owner=user["id"], created=stamp, updated=stamp,
                      **payload.model_dump(exclude={"run"}))
        check_request(scout)
        session.add(scout)
    run = request.app.state.runs.create(scout.id) if payload.run else None
    return {"scout": scout_out(scout), "run": run_out(run) if run else None}


@router.post("/scouts/{scout_id}/runs", status_code=202, response_model=RunOut)
def create_run(scout_id: str, request: HTTPRequest, payload: RunIn | None = None, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        scout = owned_scout(session, scout_id, user)
        if scout.archived:
            raise HTTPException(409, "Restore this scout before running it.")
    payload = payload or RunIn()
    overrides = {key: value for key, value in payload.model_dump(include={"titles", "window_days", "web_search"})
                 .items() if value is not None}
    return run_out(request.app.state.runs.create(
        scout_id, trigger="suggestion" if payload.from_suggestion else "user", titles=payload.titles,
        overrides=overrides, drop_preference=payload.drop_preference, from_suggestion=payload.from_suggestion))


def claims_of(session, run_id):
    rows = session.scalars(select(Claim).where(Claim.run_id == run_id).order_by(Claim.key)).all()
    return {row.key: {key: getattr(row, key) for key in ("label", "value", "unit", "numerator", "denominator",
                                                         "formula", "confidence", "confidence_reason", "caveats",
                                                         "posting_ids")}
            for row in rows}


@router.get("/runs/compare", response_model=CompareOut)
def compare_runs(a: str, b: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        runs = [owned_run(session, run_id, user) for run_id in (a, b)]
        sides = []
        for run in runs:
            scout = session.get(Scout, run.scout_id)
            sides.append({"run": run_out(run), "scout": scout_out(scout),
                          "summary": run_summary(run, session.get(Brief, run.id)),
                          "claims": claims_of(session, run.id)})
    keys = sorted(set(sides[0]["claims"]) | set(sides[1]["claims"]))
    return {"a": sides[0], "b": sides[1],
            "rows": [{"key": key, "a": sides[0]["claims"].get(key), "b": sides[1]["claims"].get(key)} for key in keys]}


def changes_since_last(session, run, brief):
    current = ((brief.brief if brief else None) or {}).get("brief")
    if not current:
        return None
    rows = session.execute(select(Run, Brief).join(Brief, Brief.run_id == Run.id)
                           .where(Run.scout_id == run.scout_id, Run.number < run.number)
                           .order_by(Run.number.desc())).all()
    previous = next(((old, (found.brief or {}).get("brief")) for old, found in rows if (found.brief or {}).get("brief")), None)
    return changes(previous[0].id, previous[0].number, previous[1], current) if previous else None


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        run = owned_run(session, run_id, user)
        brief = session.get(Brief, run_id)
        applied = session.scalar(select(Step).where(Step.run_id == run_id, Step.kind == "filter.applied")
                                 .order_by(Step.seq.desc()).limit(1))
        pause = request.app.state.runs.pause(run) if run.status == "needs_input" else None
        return {**run_out(run), "brief": brief.brief if brief else None, "pause": pause,
                "claims": claims_of(session, run_id),
                "suggestions": ((brief.brief if brief else None) or {}).get("suggestions", []),
                "funnel": (applied.output or {}).get("funnel") if applied else None,
                "changes": changes_since_last(session, run, brief)}


@router.get("/runs", response_model=list[RunListItem])
def all_runs(request: HTTPRequest, status: Literal[RUN_STATUSES] | None = None,
             limit: int = Query(default=50, ge=1, le=200), user=Depends(session_user)):
    spend = (select(Step.run_id, func.sum(Step.tokens_in + Step.tokens_out).label("tokens"),
                    func.sum(Step.web_searches).label("web"), func.count().label("steps"))
             .group_by(Step.run_id).subquery())
    query = (select(Run, Scout, Brief, spend.c.tokens, spend.c.web, spend.c.steps)
             .join(Scout, Scout.id == Run.scout_id).outerjoin(Brief, Brief.run_id == Run.id)
             .outerjoin(spend, spend.c.run_id == Run.id).where(Scout.owner == user["id"]))
    if status:
        query = query.where(Run.status == status)
    with request.app.state.sessions() as session:
        rows = session.execute(query.order_by(Run.created.desc()).limit(limit)).all()
        return [{**run_out(run), "summary": run_summary(run, brief), "role": scout.role,
                 "location_label": scout.location_label, "tokens": tokens or 0, "web_searches": web or 0,
                 "steps": steps or 0} for run, scout, brief, tokens, web, steps in rows]


@router.get("/scouts/{scout_id}/runs")
def list_runs(scout_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        owned_scout(session, scout_id, user)
        runs = session.scalars(select(Run).where(Run.scout_id == scout_id).order_by(Run.number.desc())).all()
        return [run_out(run) for run in runs]


@router.get("/runs/{run_id}/steps", response_model=list[StepOut])
def list_steps(run_id: str, request: HTTPRequest, after: int = 0, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        owned_run(session, run_id, user)
        steps = session.scalars(select(Step).where(Step.run_id == run_id, Step.seq > after).order_by(Step.seq)).all()
        return [step_out(step) for step in steps]


def step_out(step):
    return {key: getattr(step, key) for key in ("seq", "parent_seq", "kind", "title", "actor", "status", "started",
                                                 "finished", "input", "output", "reason", "tokens_in", "tokens_out",
                                                 "web_searches")}


POSTING_FIELDS = ("id", "provider_id", "source", "via", "url", "title", "title_group", "company", "location",
                  "created", "date_estimated", "undated", "pay", "work_mode", "seniority", "fate", "fate_reason", "duplicate_of",
                  "found_by_step")


@router.get("/runs/{run_id}/postings", response_model=PostingsPage)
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


@router.get("/me", response_model=MeOut)
def get_me(request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        return me_out(session.get(User, user["id"]))


@router.patch("/me", response_model=MeOut)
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


def owned_brief(session, run_id, user):
    owned_run(session, run_id, user)
    brief = session.get(Brief, run_id)
    if brief is None:
        raise HTTPException(404, "This run has no brief yet.")
    return brief


@router.get("/runs/{run_id}/brief.json")
def brief_json(run_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        brief = owned_brief(session, run_id, user)
        return {"schema_version": brief.schema_version, "run_id": run_id, **brief.brief,
                "claims": claims_of(session, run_id)}


@router.get("/runs/{run_id}/brief.md", response_class=PlainTextResponse)
def brief_markdown(run_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        brief = owned_brief(session, run_id, user)
        return PlainTextResponse(brief.markdown, media_type="text/markdown; charset=utf-8",
                                 headers={"Content-Disposition": f'attachment; filename="scour-{run_id}.md"'})


@router.get("/inbox", response_model=list[InboxItem])
def inbox(request: HTTPRequest, user=Depends(session_user)):
    runs = request.app.state.runs
    with request.app.state.sessions() as session:
        rows = session.execute(select(Run, Scout).join(Scout, Scout.id == Run.scout_id)
                               .where(Scout.owner == user["id"], Run.status == "needs_input")
                               .order_by(Run.created)).all()
        return [{"run": run_out(run), "scout": scout_out(scout), "pause": runs.pause(run)} for run, scout in rows]


@router.get("/health/sources", response_model=HealthOut)
def health_sources(request: HTTPRequest, user=Depends(session_user)):
    sessions = request.app.state.sessions
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    fortnight = (datetime.now(timezone.utc) - timedelta(days=13)).strftime("%Y-%m-%d")
    day = func.substr(Step.started, 1, 10)
    with sessions() as session:
        sources = session.scalars(select(SourceStatus).order_by(SourceStatus.source, SourceStatus.board)).all()
        calls = session.execute(select(day, Step.web_searches > 0, Step.status, func.count())
                                .where(Step.kind == "tool.called", day >= fortnight)
                                .group_by(day, Step.web_searches > 0, Step.status)).all()
        days = {}
        for when, web, status, count in calls:
            row = days.setdefault((when, web), {"source": "Google Jobs" if web else "Employer boards", "day": when,
                                                "ok": 0, "failed": 0})
            row["ok" if status == "ok" else "failed"] += count
        tokens = session.scalar(select(func.coalesce(func.sum(Usage.units), 0))
                                .where(Usage.provider == "groq", Usage.day == today))
        failed = session.execute(select(Run, Scout).join(Scout, Scout.id == Run.scout_id)
                                 .where(Scout.owner == user["id"], Run.status == "failed", Run.created >= week_ago)
                                 .order_by(Run.created.desc())).all()
        return {"sources": [{key: getattr(row, key) for key in ("source", "board", "last_ok", "last_error",
                                                                "last_checked")} for row in sources],
                "days": sorted(days.values(), key=lambda row: (row["source"], row["day"])),
                "serpapi_searches_this_month": web_searches_this_month(sessions),
                "serpapi_monthly_limit": WEB_MONTHLY_STOP,
                "groq_tokens_today": tokens,
                "failed_runs": [{**run_out(run), "role": scout.role, "location_label": scout.location_label}
                                for run, scout in failed]}


class WebhookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=500)
    events: list[Literal[EVENTS]] = Field(default=list(EVENTS), min_length=1)


class WebhookOut(BaseModel):
    id: str
    url: str
    events: list[str]
    created: str
    last_sent: str | None
    last_status: int | None
    last_error: str | None


class WebhookCreated(WebhookOut):
    secret: str


def webhook_out(hook):
    return {key: getattr(hook, key) for key in WebhookOut.model_fields}


@router.post("/webhooks", status_code=201, response_model=WebhookCreated)
def create_webhook(payload: WebhookIn, request: HTTPRequest, user=Depends(session_user)):
    try:
        url = check_url(payload.url.strip(), request.app.state.webhooks.allow_private)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    with request.app.state.sessions.begin() as session:
        if session.scalar(select(func.count()).select_from(Webhook).where(Webhook.owner == user["id"])) >= 10:
            raise HTTPException(409, "You can have at most 10 webhooks.")
        hook = Webhook(id=str(uuid4()), owner=user["id"], url=url, secret=secrets.token_urlsafe(32),
                       events=sorted(set(payload.events)), created=now())
        session.add(hook)
        return {**webhook_out(hook), "secret": hook.secret}


@router.get("/webhooks", response_model=list[WebhookOut])
def list_webhooks(request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions() as session:
        hooks = session.scalars(select(Webhook).where(Webhook.owner == user["id"]).order_by(Webhook.created)).all()
        return [webhook_out(hook) for hook in hooks]


@router.delete("/webhooks/{webhook_id}", status_code=204)
def delete_webhook(webhook_id: str, request: HTTPRequest, user=Depends(session_user)):
    with request.app.state.sessions.begin() as session:
        hook = session.get(Webhook, webhook_id)
        if hook is None or hook.owner != user["id"]:
            raise HTTPException(404, "Webhook not found.")
        session.delete(hook)
    return Response(status_code=204)
