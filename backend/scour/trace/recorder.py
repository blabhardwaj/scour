from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from sqlalchemy import func, select

from scour.db.models import Step


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class MemoryRecorder:
    def __init__(self):
        self.lock = Lock()
        self.steps = []
        self.seq = 0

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


class TraceRecorder(MemoryRecorder):
    def __init__(self, sessions, run_id, publish=None):
        super().__init__()
        self.sessions = sessions
        self.run_id = run_id
        self.publish = publish
        with sessions() as session:
            self.seq = session.scalar(select(func.max(Step.seq)).where(Step.run_id == run_id)) or 0

    def save(self, record):
        with self.sessions.begin() as session:
            session.add(Step(id=str(uuid4()), run_id=self.run_id, **record))
        if self.publish:
            self.publish(self.run_id, record)


def recorder_of(config):
    return (config or {}).get("configurable", {}).get("recorder") or NullRecorder()
