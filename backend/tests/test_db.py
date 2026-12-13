import json
import sqlite3

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import inspect

from scour.agent.graph import build_graph
from scour.agent.intake import Request
from scour.agent.serde import serializer
from scour.db.models import Base
from scour.db.session import engine_for, upgrade
from conftest import FakeBoards, fake_deps

LEGACY_TABLES = {"users", "sessions"}
LEGACY = """
    CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
        salt BLOB NOT NULL, password_hash BLOB NOT NULL);
    CREATE TABLE sessions (digest TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id), expires REAL NOT NULL);
    CREATE TABLE searches (id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id),
        updated TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE research_results (search_id TEXT PRIMARY KEY REFERENCES searches(id), result TEXT NOT NULL);
    CREATE INDEX searches_owner ON searches(owner, updated DESC);
"""


def drift(path):
    engine = engine_for(path)
    with engine.connect() as connection:
        changes = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()
    flat = [item for change in changes for item in (change if isinstance(change, list) else [change])]
    return [change for change in flat if not (change[0] == "modify_nullable" and change[2] in LEGACY_TABLES)]


def test_fresh_database_matches_the_models(tmp_path):
    path = tmp_path / "workspace.sqlite3"
    upgrade(path)
    upgrade(path)
    engine = engine_for(path)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    assert {"users", "sessions", "scouts", "runs", "steps", "postings", "claims", "briefs", "usage",
            "source_status"} <= tables
    assert not {"accounts", "searches", "research_results"} & tables
    assert drift(path) == []


def test_old_searches_become_scouts(tmp_path):
    path = tmp_path / "workspace.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.executescript(LEGACY)
        connection.execute("INSERT INTO accounts VALUES ('u1', 'Owner', 'o@example.test', x'00', x'00')")
        connection.execute("INSERT INTO sessions VALUES ('d1', 'u1', 1e12)")
        connection.execute("INSERT INTO searches VALUES ('t1', 'u1', '2026-12-01T10:00:00+00:00', 1)")
        connection.execute("INSERT INTO searches VALUES ('t2', 'u1', '2026-12-02T10:00:00+00:00', 0)")
        connection.execute("INSERT INTO research_results VALUES ('t1', ?)", (json.dumps({"brief": {"role": "x"}}),))
    with sqlite3.connect(tmp_path / "checkpoints.sqlite3", check_same_thread=False) as connection:
        graph = build_graph(SqliteSaver(connection, serde=serializer()), fake_deps(None, FakeBoards([])))
        graph.invoke({"request": Request(role="Data analyst", location="Bengaluru")},
                     {"configurable": {"thread_id": "t1"}})
    upgrade(path)
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        user = connection.execute("SELECT * FROM users").fetchone()
        scouts = {row["id"]: dict(row) for row in connection.execute("SELECT * FROM scouts")}
        runs = connection.execute("SELECT * FROM runs").fetchall()
        briefs = connection.execute("SELECT * FROM briefs").fetchall()
        assert connection.execute("SELECT owner FROM sessions").fetchone()[0] == "u1"
    assert user["require_plan_approval"] == 0
    assert scouts["t1"]["role"] == "Data analyst" and scouts["t1"]["location_label"].startswith("Bengaluru")
    assert scouts["t1"]["archived"] == 1 and scouts["t1"]["created"] == "2026-12-01T10:00:00+00:00"
    assert scouts["t2"]["role"] == "Unknown role"
    assert len(runs) == 1 and runs[0]["scout_id"] == "t1" and runs[0]["number"] == 1 and runs[0]["status"] == "done"
    assert json.loads(runs[0]["request_snapshot"])["role"] == "Data analyst"
    assert len(briefs) == 1 and json.loads(briefs[0]["brief"]) == {"role": "x"}
    engine = engine_for(path)
    assert not {"searches", "research_results"} & set(inspect(engine).get_table_names())
    engine.dispose()
    assert drift(path) == []
