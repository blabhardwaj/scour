"""Platform tables; accounts become users and saved searches become scouts."""
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ID = sa.String(36)


def create_tables():
    op.create_table(
        "scouts", sa.Column("id", ID, primary_key=True), sa.Column("owner", sa.Text, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.Text, nullable=False), sa.Column("location_label", sa.Text, nullable=False),
        sa.Column("place_id", sa.Text), sa.Column("seniority", sa.Text), sa.Column("work_mode", sa.Text),
        sa.Column("currency", sa.Text), sa.Column("archived", sa.Boolean, nullable=False, server_default="0"),
        sa.Column("schedule", sa.Text), sa.Column("created", sa.Text, nullable=False),
        sa.Column("updated", sa.Text, nullable=False))
    op.create_index("scouts_owner", "scouts", ["owner", "updated"])
    op.create_table(
        "runs", sa.Column("id", ID, primary_key=True), sa.Column("scout_id", ID, sa.ForeignKey("scouts.id"), nullable=False),
        sa.Column("number", sa.Integer, nullable=False), sa.Column("status", sa.Text, nullable=False),
        sa.Column("trigger", sa.Text, nullable=False), sa.Column("request_snapshot", sa.JSON, nullable=False),
        sa.Column("plan", sa.JSON), sa.Column("graph_thread_id", sa.Text, nullable=False),
        sa.Column("created", sa.Text, nullable=False), sa.Column("started", sa.Text), sa.Column("finished", sa.Text),
        sa.Column("error_code", sa.Text), sa.Column("error_message", sa.Text),
        sa.UniqueConstraint("scout_id", "number"))
    op.create_index("runs_status", "runs", ["status", "created"])
    op.create_table(
        "steps", sa.Column("id", ID, primary_key=True), sa.Column("run_id", ID, sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("seq", sa.Integer, nullable=False), sa.Column("parent_seq", sa.Integer),
        sa.Column("kind", sa.Text, nullable=False), sa.Column("title", sa.Text, nullable=False),
        sa.Column("actor", sa.Text, nullable=False), sa.Column("status", sa.Text, nullable=False),
        sa.Column("started", sa.Text, nullable=False), sa.Column("finished", sa.Text), sa.Column("input", sa.JSON),
        sa.Column("output", sa.JSON), sa.Column("reason", sa.Text),
        sa.Column("tokens_in", sa.Integer, nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer, nullable=False, server_default="0"),
        sa.Column("web_searches", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("run_id", "seq"))
    op.create_table(
        "postings", sa.Column("id", ID, primary_key=True), sa.Column("run_id", ID, sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("source", sa.Text, nullable=False), sa.Column("via", sa.Text),
        sa.Column("provider_id", sa.Text, nullable=False), sa.Column("url", sa.Text),
        sa.Column("title", sa.Text, nullable=False), sa.Column("title_group", sa.Text), sa.Column("company", sa.Text),
        sa.Column("location", sa.Text), sa.Column("created", sa.Text),
        sa.Column("date_estimated", sa.Boolean, nullable=False, server_default="0"),
        sa.Column("undated", sa.Boolean, nullable=False, server_default="0"), sa.Column("snippet", sa.Text),
        sa.Column("pay", sa.JSON), sa.Column("work_mode", sa.Text), sa.Column("seniority", sa.Text),
        sa.Column("fate", sa.Text, nullable=False), sa.Column("fate_reason", sa.Text), sa.Column("duplicate_of", ID),
        sa.Column("found_by_step", sa.Integer))
    op.create_index("postings_run_fate", "postings", ["run_id", "fate"])
    op.create_table(
        "claims", sa.Column("id", ID, primary_key=True), sa.Column("run_id", ID, sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("key", sa.Text, nullable=False), sa.Column("label", sa.Text, nullable=False),
        sa.Column("value", sa.JSON), sa.Column("unit", sa.Text), sa.Column("numerator", sa.Float),
        sa.Column("denominator", sa.Float), sa.Column("formula", sa.Text),
        sa.Column("confidence", sa.Text, nullable=False), sa.Column("confidence_reason", sa.Text),
        sa.Column("caveats", sa.JSON, nullable=False), sa.Column("posting_ids", sa.JSON, nullable=False),
        sa.UniqueConstraint("run_id", "key"))
    op.create_table(
        "briefs", sa.Column("run_id", ID, sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("schema_version", sa.Integer, nullable=False), sa.Column("brief", sa.JSON, nullable=False),
        sa.Column("markdown", sa.Text, nullable=False))
    op.create_table(
        "usage", sa.Column("id", ID, primary_key=True), sa.Column("day", sa.Text, nullable=False),
        sa.Column("provider", sa.Text, nullable=False), sa.Column("run_id", ID, sa.ForeignKey("runs.id")),
        sa.Column("units", sa.Integer, nullable=False))
    op.create_index("usage_provider_day", "usage", ["provider", "day"])
    op.create_table(
        "source_status", sa.Column("source", sa.Text, primary_key=True), sa.Column("board", sa.Text, primary_key=True),
        sa.Column("last_ok", sa.Text), sa.Column("last_error", sa.Text),
        sa.Column("last_checked", sa.Text, nullable=False))


def saved_state(folder):
    path = folder / "checkpoints.sqlite3"
    if not path.exists():
        return lambda thread_id: {}
    from langgraph.checkpoint.sqlite import SqliteSaver
    from scour.agent.serde import serializer
    saver = SqliteSaver(sqlite3.connect(path, check_same_thread=False), serde=serializer())

    def load(thread_id):
        found = saver.get_tuple({"configurable": {"thread_id": thread_id}})
        return found.checkpoint["channel_values"] if found else {}

    return load


def brief_markdown(result):
    from scour.agent.graph import ResearchResult
    from scour.analysis.brief import markdown
    try:
        parsed = ResearchResult.model_validate(result)
        return markdown(parsed.brief, parsed.evidence) if parsed.brief else ""
    except ValueError:
        return ""


def copy_searches(connection):
    folder = Path(connection.engine.url.database).parent
    state = saved_state(folder)
    searches = connection.execute(sa.text(
        "SELECT searches.*, research_results.result FROM searches "
        "LEFT JOIN research_results ON research_results.search_id = searches.id")).mappings().all()
    for search in searches:
        request = state(search["id"]).get("request")
        values = request.model_dump() if request is not None else {}
        connection.execute(sa.text(
            "INSERT INTO scouts (id, owner, role, location_label, place_id, seniority, work_mode, currency, archived, "
            "created, updated) VALUES (:id, :owner, :role, :location, :place_id, :seniority, :work_mode, :currency, "
            ":archived, :updated, :updated)"),
            {"id": search["id"], "owner": search["owner"], "role": values.get("role") or "Unknown role",
             "location": values.get("location") or "Unknown location", "place_id": values.get("place_id"),
             "seniority": values.get("seniority"), "work_mode": values.get("work_mode"),
             "currency": values.get("currency"), "archived": bool(search["archived"]), "updated": search["updated"]})
        if not search["result"]:
            continue
        result = json.loads(search["result"])
        run_id = str(uuid4())
        connection.execute(sa.text(
            "INSERT INTO runs (id, scout_id, number, status, trigger, request_snapshot, plan, graph_thread_id, created, "
            "started, finished) VALUES (:id, :scout, 1, 'done', 'user', :request, :plan, :thread, :at, :at, :at)"),
            {"id": run_id, "scout": search["id"], "request": json.dumps(values), "thread": search["id"],
             "plan": json.dumps(result.get("plan")) if result.get("plan") else None, "at": search["updated"]})
        if isinstance(result.get("brief"), dict):
            connection.execute(sa.text(
                "INSERT INTO briefs (run_id, schema_version, brief, markdown) VALUES (:run, 0, :brief, :markdown)"),
                {"run": run_id, "brief": json.dumps(result["brief"]), "markdown": brief_markdown(result)})


def upgrade():
    op.execute("ALTER TABLE accounts RENAME TO users")
    op.execute("ALTER TABLE users ADD COLUMN require_plan_approval BOOLEAN NOT NULL DEFAULT 0")
    create_tables()
    copy_searches(op.get_bind())


def downgrade():
    raise NotImplementedError
