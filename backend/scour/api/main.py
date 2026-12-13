import os
import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from langgraph.checkpoint.sqlite import SqliteSaver

from scour import REPO as ROOT, fake_mode
from scour.agent.graph import Deps, build_graph
from scour.agent.serde import serializer
from scour.fake import offline_deps
from scour.api import v1
from scour.db.session import engine_for, sessions_for, upgrade
from scour.runs.service import RunService
from scour.trace.events import Broker
from scour.webhooks import Deliverer


load_dotenv(ROOT / ".env")
DEPS = offline_deps() if fake_mode() else Deps()


@asynccontextmanager
async def lifespan(app):
    folder = Path(os.getenv("SCOUR_DATA_DIR") or ROOT / ".local")
    app.state.database = folder / "workspace.sqlite3"
    upgrade(app.state.database)
    engine = engine_for(app.state.database)
    app.state.sessions = sessions_for(engine)
    with closing(sqlite3.connect(folder / "checkpoints.sqlite3", check_same_thread=False)) as connection:
        saver = SqliteSaver(connection, serde=serializer())
        app.state.graph = build_graph(saver, DEPS)
        app.state.broker = Broker()
        app.state.webhooks = Deliverer(app.state.sessions, allow_private=os.getenv("SCOUR_WEBHOOK_ALLOW_PRIVATE") == "1")
        app.state.runs = RunService(app.state.sessions, app.state.graph, broker=app.state.broker,
                                    webhooks=app.state.webhooks)
        app.state.runs.recover()
        if (seconds := float(os.getenv("SCOUR_SCHEDULE_SECONDS") or "600")) > 0:
            app.state.runs.start_scheduler(seconds)
        yield
        app.state.runs.shutdown()
        app.state.webhooks.shutdown()
    engine.dispose()


app = FastAPI(title="scour.", lifespan=lifespan, version="1",
              description="Hiring market research API. Start with docs/API.md in the repository.")
app.include_router(v1.router)
DIST = ROOT / "web" / "dist"


@app.get("/{path:path}", include_in_schema=False)
async def dashboard(path: str):
    if path.startswith("api/") or path == "api":
        raise HTTPException(404, "Not found.")
    if not (DIST / "index.html").is_file():
        raise HTTPException(404, "The dashboard is not built. Run npm run build in web/.")
    target = (DIST / path).resolve()
    if path and target.is_file() and DIST.resolve() in target.parents:
        return FileResponse(target)
    return FileResponse(DIST / "index.html")
