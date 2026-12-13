from collections import Counter
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert

from scour.db.models import Posting, SourceStatus, Step, Usage
from scour.trace.ledger import DROPPED_LIMIT


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def month_start():
    return datetime.now(timezone.utc).strftime("%Y-%m-01")


class MemoryRecorder:
    def __init__(self, web_used=0):
        self.lock = Lock()
        self.steps = []
        self.seq = 0
        self.web_used = web_used
        self.postings = []
        self.unstored = Counter()
        self.dropped_stored = 0
        self.seen = set()
        self.source_status = {}

    def ledger(self, rows):
        with self.lock:
            keep = []
            for row in rows:
                if row.get("id") and row["fate"] != "kept" and row["id"] in self.seen:
                    continue
                if row.get("id"):
                    self.seen.add(row["id"])
                if row["fate"] != "kept" and self.dropped_stored >= DROPPED_LIMIT:
                    self.unstored[row["fate"]] += 1
                    continue
                self.dropped_stored += row["fate"] != "kept"
                keep.append({"id": row.get("id") or str(uuid4()), **row})
            if keep:
                self.save_postings(keep)

    def save_postings(self, rows):
        self.postings.extend(rows)

    def sources(self, checks):
        now = stamp()
        for source, board, error in checks:
            old = self.source_status.get((source, board), {})
            self.source_status[(source, board)] = {"last_ok": old.get("last_ok") if error else now,
                                                   "last_error": error, "last_checked": now}

    def fate_counts(self):
        return Counter(row["fate"] for row in self.postings) + self.unstored

    def web_searches_this_month(self):
        return self.web_used + sum(step.get("web_searches", 0) for step in self.steps)

    def step(self, kind, title, actor="system", status="ok", **details):
        with self.lock:
            self.seq += 1
            record = {"seq": self.seq, "kind": kind, "title": title[:300], "actor": actor, "status": status,
                      "started": details.pop("started", None) or stamp(), "finished": stamp(), **details}
            self.save(record)
            return self.seq

    def save(self, record):
        self.steps.append(record)


class NullRecorder(MemoryRecorder):
    def save(self, record):
        pass

    def save_postings(self, rows):
        pass


class TraceRecorder(MemoryRecorder):
    def __init__(self, sessions, run_id, publish=None):
        super().__init__()
        self.sessions = sessions
        self.run_id = run_id
        self.publish = publish
        with sessions() as session:
            self.seq = session.scalar(select(func.max(Step.seq)).where(Step.run_id == run_id)) or 0

    def web_searches_this_month(self):
        return web_searches_this_month(self.sessions)

    def save_postings(self, rows):
        with self.sessions.begin() as session:
            for row in rows:
                session.merge(Posting(run_id=self.run_id, **row))

    def sources(self, checks):
        now = stamp()
        rows = list({(source, board): {"source": source, "board": board, "last_ok": None if error else now,
                                       "last_error": error, "last_checked": now}
                     for source, board, error in checks}.values())
        if not rows:
            return
        upsert = insert(SourceStatus).values(rows)
        upsert = upsert.on_conflict_do_update(index_elements=["source", "board"], set_={
            "last_ok": func.coalesce(upsert.excluded.last_ok, SourceStatus.last_ok),
            "last_error": upsert.excluded.last_error, "last_checked": upsert.excluded.last_checked})
        with self.sessions.begin() as session:
            session.execute(upsert)

    def fate_counts(self):
        with self.sessions() as session:
            stored = Counter(dict(session.execute(select(Posting.fate, func.count()).where(
                Posting.run_id == self.run_id).group_by(Posting.fate)).all()))
        return stored + self.unstored

    def save(self, record):
        day = record["finished"][:10]
        with self.sessions.begin() as session:
            session.add(Step(id=str(uuid4()), run_id=self.run_id, **record))
            tokens = record.get("tokens_in", 0) + record.get("tokens_out", 0)
            for provider, units in (("groq", tokens), ("serpapi", record.get("web_searches", 0))):
                if units:
                    session.add(Usage(id=str(uuid4()), day=day, provider=provider, run_id=self.run_id, units=units))
        if self.publish:
            self.publish(self.run_id, record)


def web_searches_this_month(sessions):
    with sessions() as session:
        return session.scalar(select(func.coalesce(func.sum(Usage.units), 0)).where(
            Usage.provider == "serpapi", Usage.day >= month_start())) or 0


def recorder_of(config):
    return (config or {}).get("configurable", {}).get("recorder") or NullRecorder()
