import os
import re
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request as HTTPRequest, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from scour import REPO as ROOT, fake_mode
from scour.agent.graph import SERIALIZED_TYPES, Deps, ResearchResult, build_graph, run_search
from scour.agent.intake import Request
from scour.sources import JobsError
from scour.places import suggest
from scour.analysis.brief import markdown
from scour.fake import offline_deps
from scour.api.store import database, initialise, matches, now, password_digest, token_digest


load_dotenv(ROOT / ".env")
COOKIE = "scour_session"
SESSION_SECONDS = 7 * 86400
DEPS = offline_deps() if fake_mode() else Deps()


@asynccontextmanager
async def lifespan(app):
    folder = Path(os.getenv("SCOUR_DATA_DIR", ROOT / ".local"))
    app.state.database = folder / "workspace.sqlite3"
    initialise(app.state.database)
    app.state.running_searches = set()
    serializer = JsonPlusSerializer(allowed_msgpack_modules=SERIALIZED_TYPES)
    with closing(sqlite3.connect(folder / "checkpoints.sqlite3", check_same_thread=False)) as connection:
        saver = SqliteSaver(connection, serde=serializer)
        app.state.graph = build_graph(saver, DEPS)
        yield


app = FastAPI(title="scour.", lifespan=lifespan)
app.mount("/assets", StaticFiles(directory=ROOT / "web"), name="assets")



@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(ROOT / "web" / "index.html")


class Clarification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pause_id: str
    answers: dict[str, str]
    place_id: str | None = Field(default=None, max_length=12)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class Registration(Login):
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=128)


def session_user(request: HTTPRequest):
    token = request.cookies.get(COOKIE, "")
    with database(request.app.state.database) as connection:
        row = connection.execute("""
            SELECT accounts.id, accounts.name, accounts.email FROM sessions
            JOIN accounts ON accounts.id=sessions.owner
            WHERE digest=? AND expires>?
        """, (token_digest(token), time.time())).fetchone()
    if row is None:
        raise HTTPException(401, "Sign in to open your workspace.")
    return dict(row)


def sign_in(request, response, account, connection):
    token = secrets.token_urlsafe(32)
    old = request.cookies.get(COOKIE, "")
    connection.execute("DELETE FROM sessions WHERE expires<=? OR digest=?",
                       (time.time(), token_digest(old)))
    connection.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                       (token_digest(token), account["id"], time.time() + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        samesite="strict", secure=os.getenv("SCOUR_SECURE_COOKIE") == "1")
    return {key: account[key] for key in ("id", "name", "email")}


@app.post("/api/register", status_code=201)
def register(payload: Registration, request: HTTPRequest, response: Response):
    email = payload.email.strip().casefold()
    name = payload.name.strip()
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter your name and a valid email address.")
    account = {"id": uuid4().hex, "name": name, "email": email}
    salt = secrets.token_bytes(16)
    digest = password_digest(payload.password, salt)
    try:
        with database(request.app.state.database) as connection:
            connection.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, ?)",
                               (account["id"], name, email, salt, digest))
            return sign_in(request, response, account, connection)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "An account already uses this email.") from None


@app.post("/api/login")
def login(payload: Login, request: HTTPRequest, response: Response):
    with database(request.app.state.database) as connection:
        account = connection.execute("SELECT * FROM accounts WHERE email=?",
                                     (payload.email.strip().casefold(),)).fetchone()
        if not matches(payload.password, account):
            raise HTTPException(401, "Email or password is incorrect.")
        return sign_in(request, response, account, connection)


@app.post("/api/logout")
def logout(request: HTTPRequest, response: Response):
    with database(request.app.state.database) as connection:
        connection.execute("DELETE FROM sessions WHERE digest=?",
                           (token_digest(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE)
    return {"signed_out": True}


@app.get("/api/account")
def account(user=Depends(session_user)):
    return user


@app.get("/api/locations")
def locations(q: str, user=Depends(session_user)):
    return suggest(q[:120])


def owned_search(connection, thread_id, owner):
    row = connection.execute("SELECT * FROM searches WHERE id=? AND owner=?",
                             (str(thread_id), owner)).fetchone()
    if row is None:
        raise HTTPException(404, "Search not found.")
    return row


def config_for(thread_id):
    return {"configurable": {"thread_id": str(thread_id)}}


@app.get("/api/intakes")
async def searches(request: HTTPRequest, user=Depends(session_user)):
    with database(request.app.state.database) as connection:
        rows = connection.execute("""
            SELECT searches.*, json_type(research_results.result, '$.brief') = 'object' AS has_brief
            FROM searches LEFT JOIN research_results ON research_results.search_id=searches.id
            WHERE owner=? ORDER BY updated DESC, searches.rowid DESC
        """, (user["id"],)).fetchall()
    graph = request.app.state.graph
    result = []
    for row in rows:
        state = graph.get_state(config_for(row["id"]))
        result.append({**present(row["id"], state, row), "has_brief": bool(row["has_brief"])})
    return result


class Archive(BaseModel):
    archived: bool


@app.patch("/api/intakes/{thread_id}")
async def archive(thread_id: UUID, change: Archive, request: HTTPRequest, user=Depends(session_user)):
    with database(request.app.state.database) as connection:
        owned_search(connection, thread_id, user["id"])
        connection.execute("UPDATE searches SET archived=?, updated=? WHERE id=?",
                           (change.archived, now(), str(thread_id)))
    return {"archived": change.archived}

def present(thread_id, state, row):
    plan = state.values.get("approved_plan") or state.values.get("plan")
    return {
        "id": str(thread_id),
        "status": state.values["status"],
        "request": state.values["request"].model_dump(exclude_none=True),
        "questions": state.values["questions"],
        "plan": plan.model_dump() if plan and state.values["status"] == "ready" else None,
        "pause_id": next((pause.id for pause in state.interrupts), None),
        "updated": row["updated"],
        "archived": bool(row["archived"]),
    }


@app.post("/api/intakes")
async def start(payload: Request, request: HTTPRequest, user=Depends(session_user)):
    thread_id = uuid4()
    config = config_for(thread_id)
    graph = request.app.state.graph
    await run_in_threadpool(graph.invoke, {"request": payload}, config)
    with database(request.app.state.database) as connection:
        connection.execute("INSERT INTO searches (id, owner, updated) VALUES (?, ?, ?)",
                           (str(thread_id), user["id"], now()))
        row = owned_search(connection, thread_id, user["id"])
    return present(thread_id, graph.get_state(config), row)


@app.post("/api/intakes/{thread_id}/answers")
async def answer(thread_id: UUID, clarification: Clarification, request: HTTPRequest,
                 user=Depends(session_user)):
    with database(request.app.state.database) as connection:
        row = owned_search(connection, thread_id, user["id"])
    if row["archived"]:
        raise HTTPException(409, "Restore this search before continuing.")
    graph = request.app.state.graph
    config = config_for(thread_id)
    state = graph.get_state(config)
    if state.values.get("status") != "clarify" or not any(
            pause.id == clarification.pause_id for pause in state.interrupts):
        raise HTTPException(409, "This prompt is no longer active. Reopen the search.")
    if clarification.answers.keys() != state.values["questions"].keys():
        raise HTTPException(422, "Answer each question to continue.")
    values = {**state.values["request"].model_dump(), **clarification.answers}
    if "location" in clarification.answers:
        values["place_id"] = clarification.place_id
    try:
        Request.model_validate(values)
    except ValidationError:
        raise HTTPException(422, "Check your answers and choose a listed location if one is required.") from None
    answers = {**clarification.answers, "place_id": clarification.place_id}
    await run_in_threadpool(graph.invoke, Command(resume={clarification.pause_id: answers}), config)
    with database(request.app.state.database) as connection:
        connection.execute("UPDATE searches SET updated=? WHERE id=?", (now(), str(thread_id)))
        row = owned_search(connection, thread_id, user["id"])
    return present(thread_id, graph.get_state(config), row)


@app.put("/api/intakes/{thread_id}")
async def revise(thread_id: UUID, payload: Request, request: HTTPRequest,
                 user=Depends(session_user)):
    graph = request.app.state.graph
    config = config_for(thread_id)
    with database(request.app.state.database) as connection:
        row = owned_search(connection, thread_id, user["id"])
    state = graph.get_state(config)
    if row["archived"] or state.values.get("status") == "clarify" or str(thread_id) in request.app.state.running_searches:
        raise HTTPException(409, "Restore or resume this search to change it.")
    await run_in_threadpool(graph.invoke, {"request": payload, "history": [], "question_history": []}, config)
    with database(request.app.state.database) as connection:
        connection.execute("DELETE FROM research_results WHERE search_id=?", (str(thread_id),))
        connection.execute("UPDATE searches SET updated=? WHERE id=?", (now(), str(thread_id)))
        row = owned_search(connection, thread_id, user["id"])
    return present(thread_id, graph.get_state(config), row)



@app.get("/api/intakes/{thread_id}/research")
async def read_research(thread_id: UUID, request: HTTPRequest, user=Depends(session_user)):
    with database(request.app.state.database) as connection:
        owned_search(connection, thread_id, user["id"])
        row = connection.execute("SELECT result FROM research_results WHERE search_id=?",
                                 (str(thread_id),)).fetchone()
    return ResearchResult.model_validate_json(row["result"]) if row else None


@app.get("/api/intakes/{thread_id}/research/export/{format}")
async def export_research(thread_id: UUID, format: str, request: HTTPRequest,
                          user=Depends(session_user)):
    result = await read_research(thread_id, request, user)
    if result is None or result.brief is None:
        raise HTTPException(404, "Run the search to create a brief first.")
    if format == "json":
        body, content_type = result.model_dump_json(indent=2), "application/json"
    elif format == "md":
        body, content_type = markdown(result.brief, result.evidence), "text/markdown"
    else:
        raise HTTPException(404, "Choose JSON or Markdown.")
    return Response(content=body, media_type=content_type, headers={
        "Content-Disposition": f'attachment; filename="scour-market-brief.{format}"',
        "Cache-Control": "no-store",
    })


class PlanEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: list[str] | None = Field(default=None, max_length=4)


@app.post("/api/intakes/{thread_id}/research")
async def research(thread_id: UUID, request: HTTPRequest, edit: PlanEdit | None = None,
                   user=Depends(session_user)):
    key = str(thread_id)
    active = request.app.state.running_searches
    graph = request.app.state.graph
    config = config_for(thread_id)
    state = graph.get_state(config)
    with database(request.app.state.database) as connection:
        row = owned_search(connection, thread_id, user["id"])
    if row["archived"] or state.values.get("status") != "ready":
        raise HTTPException(409, "Restore the search and confirm its scope before running it.")
    if key in active:
        raise HTTPException(409, "A search is already running for this request.")
    active.add(key)
    try:
        result = await run_in_threadpool(run_search, graph, config, edit.titles if edit else None)
        with database(request.app.state.database) as connection:
            connection.execute("INSERT OR REPLACE INTO research_results VALUES (?, ?)",
                               (key, result.model_dump_json()))
            connection.execute("UPDATE searches SET updated=? WHERE id=?", (now(), key))
        return result
    except JobsError as error:
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after is not None else None
        raise HTTPException(error.status_code, str(error), headers=headers) from None
    finally:
        active.discard(key)
