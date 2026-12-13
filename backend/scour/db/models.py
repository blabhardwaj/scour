from typing import Any

from sqlalchemy import JSON, REAL, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

RUN_STATUSES = ("queued", "running", "needs_input", "done", "partial", "failed", "cancelled")
STEP_ACTORS = ("model", "rule", "user", "system")
STEP_STATUSES = ("ok", "rejected", "error", "waiting")
FATES = ("kept", "title_mismatch", "location_mismatch", "too_old", "seniority_mismatch", "work_mode_mismatch",
         "duplicate", "unparseable")


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, unique=True)
    salt: Mapped[bytes] = mapped_column(LargeBinary)
    password_hash: Mapped[bytes] = mapped_column(LargeBinary)
    require_plan_approval: Mapped[bool] = mapped_column(default=False, server_default="0")


class Session(Base):
    __tablename__ = "sessions"
    digest: Mapped[str] = mapped_column(Text, primary_key=True)
    owner: Mapped[str] = mapped_column(Text, ForeignKey("users.id"))
    expires: Mapped[float] = mapped_column(REAL)


class Search(Base):
    __tablename__ = "searches"
    __table_args__ = (Index("searches_owner", "owner", "updated"),)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    owner: Mapped[str] = mapped_column(Text, ForeignKey("users.id"))
    updated: Mapped[str] = mapped_column(Text)
    archived: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class ResearchResult(Base):
    __tablename__ = "research_results"
    search_id: Mapped[str] = mapped_column(Text, ForeignKey("searches.id"), primary_key=True)
    result: Mapped[str] = mapped_column(Text)


class Scout(Base):
    __tablename__ = "scouts"
    __table_args__ = (Index("scouts_owner", "owner", "updated"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner: Mapped[str] = mapped_column(Text, ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(Text)
    location_label: Mapped[str] = mapped_column(Text)
    place_id: Mapped[str | None] = mapped_column(Text)
    seniority: Mapped[str | None] = mapped_column(Text)
    work_mode: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(default=False, server_default="0")
    schedule: Mapped[str | None] = mapped_column(Text)
    created: Mapped[str] = mapped_column(Text)
    updated: Mapped[str] = mapped_column(Text)


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (UniqueConstraint("scout_id", "number"), Index("runs_status", "status", "created"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scout_id: Mapped[str] = mapped_column(String(36), ForeignKey("scouts.id"))
    number: Mapped[int]
    status: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text, default="user")
    request_snapshot: Mapped[dict[str, Any]]
    plan: Mapped[dict[str, Any] | None]
    graph_thread_id: Mapped[str] = mapped_column(Text)
    created: Mapped[str] = mapped_column(Text)
    started: Mapped[str | None] = mapped_column(Text)
    finished: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)


class Step(Base):
    __tablename__ = "steps"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id"))
    seq: Mapped[int]
    parent_seq: Mapped[int | None]
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    started: Mapped[str] = mapped_column(Text)
    finished: Mapped[str | None] = mapped_column(Text)
    input: Mapped[dict[str, Any] | None]
    output: Mapped[dict[str, Any] | None]
    reason: Mapped[str | None] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column(default=0, server_default="0")
    tokens_out: Mapped[int] = mapped_column(default=0, server_default="0")
    web_searches: Mapped[int] = mapped_column(default=0, server_default="0")


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (Index("postings_run_fate", "run_id", "fate"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id"))
    source: Mapped[str] = mapped_column(Text)
    via: Mapped[str | None] = mapped_column(Text)
    provider_id: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    title_group: Mapped[str | None] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    created: Mapped[str | None] = mapped_column(Text)
    date_estimated: Mapped[bool] = mapped_column(default=False, server_default="0")
    undated: Mapped[bool] = mapped_column(default=False, server_default="0")
    snippet: Mapped[str | None] = mapped_column(Text)
    pay: Mapped[dict[str, Any] | None]
    work_mode: Mapped[str | None] = mapped_column(Text)
    seniority: Mapped[str | None] = mapped_column(Text)
    fate: Mapped[str] = mapped_column(Text)
    fate_reason: Mapped[str | None] = mapped_column(Text)
    duplicate_of: Mapped[str | None] = mapped_column(String(36))
    found_by_step: Mapped[int | None]


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (UniqueConstraint("run_id", "key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id"))
    key: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    value: Mapped[dict[str, Any] | None]
    unit: Mapped[str | None] = mapped_column(Text)
    numerator: Mapped[float | None] = mapped_column(Float)
    denominator: Mapped[float | None] = mapped_column(Float)
    formula: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(Text)
    confidence_reason: Mapped[str | None] = mapped_column(Text)
    caveats: Mapped[list[Any]]
    posting_ids: Mapped[list[Any]]


class Brief(Base):
    __tablename__ = "briefs"
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id"), primary_key=True)
    schema_version: Mapped[int]
    brief: Mapped[dict[str, Any]]
    markdown: Mapped[str] = mapped_column(Text)


class Usage(Base):
    __tablename__ = "usage"
    __table_args__ = (Index("usage_provider_day", "provider", "day"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    day: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    run_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("runs.id"))
    units: Mapped[int]


class SourceStatus(Base):
    __tablename__ = "source_status"
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    board: Mapped[str] = mapped_column(Text, primary_key=True)
    last_ok: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_checked: Mapped[str] = mapped_column(Text)
