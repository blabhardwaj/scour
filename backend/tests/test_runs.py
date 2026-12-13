from pathlib import Path
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from scour.agent.graph import build_graph
from scour.agent.intake import Request
from scour.db.models import Run, Scout, User
from scour.db.session import engine_for, sessions_for, upgrade
from scour.fake import offline_deps
from scour.runs.service import RunService, now
from conftest import FakeBoards, fake_deps


def wait_for(client, run_id, statuses=("done", "failed", "needs_input"), seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        run = client.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in statuses:
            return run
        time.sleep(0.05)
    raise AssertionError(f"Run stuck in {run['status']}")


def offline_client(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SCOUR_FAKE_SOURCES", "1")
    monkeypatch.setattr("scour.api.main.DEPS", offline_deps())
    from scour.api.main import app
    return TestClient(app)


def test_runs_are_queued_and_finish_in_the_background(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        created = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()
        scout, first = created["scout"], created["run"]
        assert first["status"] == "queued" and first["number"] == 1
        started = time.perf_counter()
        second = client.post(f"/api/v1/scouts/{scout['id']}/runs").json()
        assert time.perf_counter() - started < 0.2
        assert second["status"] == "queued" and second["number"] == 2
        done = [wait_for(client, run["id"]) for run in (first, second)]
        assert [run["status"] for run in done] == ["done", "done"]
        assert done[0]["brief"]["matched"] >= 15 and done[0]["plan"]["titles"]
        assert done[0]["brief"] is not done[1]["brief"]
        assert [run["number"] for run in client.get(f"/api/v1/scouts/{scout['id']}/runs").json()] == [2, 1]
        broad = client.post("/api/v1/scouts", json={"role": "Engineer", "location_label": "Austin"}).json()
        assert wait_for(client, broad["run"]["id"])["status"] == "needs_input"
        client.post("/api/v1/auth/logout")
        client.post("/api/v1/auth/register", json={"name": "B", "email": "b@example.test", "password": "offline password"})
        assert client.get(f"/api/v1/runs/{first['id']}").status_code == 404
        assert client.post(f"/api/v1/scouts/{scout['id']}/runs").status_code == 404


def test_a_missing_model_key_fails_the_run(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with offline_client(tmp_path, monkeypatch) as client:
        monkeypatch.delenv("SCOUR_FAKE_SOURCES")
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        failed = wait_for(client, run["id"])
        assert failed["status"] == "failed" and failed["error_code"] == "503" and "GROQ_API_KEY" in failed["error_message"]


def test_restart_marks_orphaned_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_FAKE_SOURCES", "1")
    path = tmp_path / "workspace.sqlite3"
    upgrade(path)
    engine = engine_for(path)
    sessions = sessions_for(engine)
    graph = build_graph(InMemorySaver(), fake_deps(None, FakeBoards([])))
    graph.invoke({"request": Request(role="Engineer", location="Texas")}, {"configurable": {"thread_id": "paused"}})
    with sessions.begin() as session:
        session.add(User(id="u", name="U", email="u@example.test", salt=b"0", password_hash=b"0"))
        session.flush()
        session.add(Scout(id="s", owner="u", role="Engineer", location_label="Texas", created=now(), updated=now()))
        session.flush()
        for number, (run_id, status) in enumerate([("lost", "running"), ("paused", "running"), ("waiting", "queued")], 1):
            session.add(Run(id=run_id, scout_id="s", number=number, status=status, request_snapshot={
                "role": "Engineer", "location": "Texas"}, graph_thread_id=run_id, created=now()))
    service = RunService(sessions, graph)
    assert service.recover() == ["waiting"]
    service.pool.shutdown(wait=True)
    with sessions() as session:
        runs = {run.id: run for run in session.query(Run)}
    engine.dispose()
    assert runs["lost"].status == "failed" and runs["lost"].error_code == "server_restarted"
    assert runs["paused"].status == "needs_input"
    assert runs["waiting"].status == "needs_input"


def test_an_offline_run_records_the_expected_trace(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        assert wait_for(client, run["id"])["status"] == "done"
        steps = client.get(f"/api/v1/runs/{run['id']}/steps").json()
        assert [step["seq"] for step in steps] == list(range(1, len(steps) + 1))
        assert [(step["kind"], step["actor"], step["status"]) for step in steps] == [
            ("request.understood", "rule", "ok"),
            ("plan.drafted", "model", "ok"),
            ("plan.approved", "rule", "ok"),
            ("tool.proposed", "model", "ok"),
            ("tool.called", "system", "ok"),
            ("tool.called", "system", "ok"),
            ("tool.called", "system", "ok"),
            ("round.checked", "rule", "ok"),
            ("filter.applied", "rule", "ok"),
            ("skills.batch", "model", "ok"),
            ("skills.batch", "model", "ok"),
            ("metrics.computed", "rule", "ok"),
            ("brief.written", "model", "ok"),
            ("run.finished", "system", "ok"),
        ]
        titles = [step["title"] for step in steps]
        assert titles[0] == "Understood the request: Data analyst in Bengaluru, Karnataka, India"
        assert titles[6].startswith("Searched Google Jobs for 'Data analyst', page 1: 10 ads,")
        assert sum(step["web_searches"] for step in steps) == 1
        assert client.get(f"/api/v1/runs/{run['id']}/steps", params={"after": 12}).json()[0]["kind"] == "brief.written"


def test_runs_write_token_and_web_search_usage(tmp_path, monkeypatch):
    from sqlalchemy import func, select
    from scour.db.models import Usage
    from scour.trace.recorder import web_searches_this_month
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        wait_for(client, run["id"])
        steps = {step["kind"]: step for step in client.get(f"/api/v1/runs/{run['id']}/steps").json()}
        assert steps["plan.drafted"]["tokens_in"] > 0 and steps["round.checked"]["tokens_in"] == 0
        sessions = client.app.state.sessions
        with sessions() as session:
            totals = dict(session.execute(select(Usage.provider, func.sum(Usage.units)).group_by(Usage.provider)).all())
        assert totals["serpapi"] == 1 and totals["groq"] > 0
        assert web_searches_this_month(sessions) == 1


def test_internal_failures_are_reported_to_keepsake(tmp_path, monkeypatch):
    import scour.report
    sent = []
    monkeypatch.setenv("KEEPSAKE_URL", "http://keepsake.test/")
    monkeypatch.setenv("KEEPSAKE_HOOK_TOKEN", "hook")
    monkeypatch.setattr(scour.report, "send", lambda target, log, source: sent.append((target, log, source)))
    now = SimpleNamespace(Thread=lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
    monkeypatch.setattr(scour.report, "threading", now)
    monkeypatch.setattr("scour.runs.service.Request.model_validate", lambda values: 1 / 0)
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        failed = wait_for(client, run["id"])
    assert failed["status"] == "failed" and failed["error_code"] == "internal"
    assert len(sent) == 1
    target, log, source = sent[0]
    assert target == ("http://keepsake.test", "hook") and source == "scour run worker"
    assert "ZeroDivisionError" in log and "Traceback" in log


def test_reporting_is_off_without_keepsake_settings():
    from scour.report import report_error
    assert report_error("nothing to send here at all", background=False) is False


def test_run_ledger_and_funnel_are_served(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        done = wait_for(client, run["id"])
        url = f"/api/v1/runs/{run['id']}/postings"
        kept = client.get(url, params={"fate": "kept", "limit": 200}).json()
        assert kept["total"] == done["brief"]["matched"] == len(kept["items"])
        assert all(item["found_by_step"] for item in kept["items"])
        everything = client.get(url, params={"limit": 200}).json()
        stages = {stage["stage"]: stage["count"] for stage in done["funnel"]}
        assert stages["found"] == everything["total"] and stages["unique"] == kept["total"]
        assert client.get(url, params={"source": "Google Jobs"}).json()["total"] > 0
        assert client.get(url, params={"q": "zzz-no-match"}).json()["total"] == 0


def read_events(client, url, headers=None):
    events, current = [], {}
    with client.stream("GET", url, headers=headers or {}) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if not line:
                if current:
                    events.append(current)
                current = {}
            elif line.startswith(":"):
                continue
            else:
                key, _, value = line.partition(": ")
                current[key] = value
    return events


def test_events_stream_live_and_replay_without_gaps_or_duplicates(tmp_path, monkeypatch):
    import json
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        url = f"/api/v1/runs/{run['id']}/events"
        live = read_events(client, url)
        steps = [event for event in live if event["event"] == "step"]
        seqs = [int(event["id"]) for event in steps]
        assert seqs == list(range(1, len(seqs) + 1)) and len(seqs) >= 14
        assert live[-1]["event"] == "run.status" and json.loads(live[-1]["data"])["status"] == "done"
        assert json.loads(steps[-1]["data"])["kind"] == "run.finished"
        resumed = read_events(client, url, {"Last-Event-ID": "5"})
        assert [int(event["id"]) for event in resumed if event["event"] == "step"] == seqs[5:]
        assert resumed[-1]["event"] == "run.status"
        client.post("/api/v1/auth/logout")
        client.post("/api/v1/auth/register", json={"name": "B", "email": "b@example.test", "password": "offline password"})
        assert client.get(url).status_code == 404


def test_events_arrive_live_while_the_run_is_working(tmp_path, monkeypatch):
    import json
    from scour.fake import FakeBoardSource
    original = FakeBoardSource.collect

    def slow(self, query, place=None):
        time.sleep(0.4)
        return original(self, query, place)

    monkeypatch.setattr(FakeBoardSource, "collect", slow)
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": "offline password"})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        events = read_events(client, f"/api/v1/runs/{run['id']}/events")
        seqs = [int(event["id"]) for event in events if event["event"] == "step"]
        assert seqs == list(range(1, len(seqs) + 1))
        assert json.loads(events[-1]["data"])["status"] == "done"
        stored = client.get(f"/api/v1/runs/{run['id']}/steps").json()
        assert [step["seq"] for step in stored] == seqs


def register(client, email="a@example.test"):
    client.post("/api/v1/auth/register", json={"name": "A", "email": email, "password": "offline password"})


def test_plan_approval_is_optional_and_answers_resume_the_run(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        register(client)
        assert client.get("/api/v1/me").json()["require_plan_approval"] is False
        assert client.patch("/api/v1/me", json={"require_plan_approval": True}).json()["require_plan_approval"]
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        waiting = wait_for(client, run["id"])
        assert waiting["status"] == "needs_input" and waiting["pause"]["kind"] == "plan"
        url = f"/api/v1/runs/{run['id']}/answers"
        assert client.post(url, json={"pause_id": "wrong"}).status_code == 409
        accepted = client.post(url, json={"pause_id": waiting["pause"]["id"], "titles": ["Data analyst", "BI analyst"]})
        assert accepted.status_code == 202
        done = wait_for(client, run["id"], ("done", "failed"))
        assert done["status"] == "done" and done["plan"]["titles"] == ["Data analyst", "BI analyst"]
        steps = client.get(f"/api/v1/runs/{run['id']}/steps").json()
        approved = next(step for step in steps if step["kind"] == "plan.approved")
        assert approved["actor"] == "user"


def test_clarification_answers_resume_the_run_and_update_the_scout(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        register(client)
        created = client.post("/api/v1/scouts", json={"role": "Engineer", "location_label": "Bengaluru"}).json()
        run = created["run"]
        waiting = wait_for(client, run["id"])
        assert waiting["pause"]["kind"] == "clarify" and "role" in waiting["pause"]["questions"]
        url = f"/api/v1/runs/{run['id']}/answers"
        assert client.post(url, json={"pause_id": waiting["pause"]["id"], "answers": {}}).status_code == 422
        answered = client.post(url, json={"pause_id": waiting["pause"]["id"], "answers": {"role": "Software engineer"}})
        assert answered.status_code == 202
        done = wait_for(client, run["id"], ("done", "failed"))
        assert done["status"] == "done" and done["brief"]["brief"]["role"] == "Software engineer"
        later = client.post(f"/api/v1/scouts/{created['scout']['id']}/runs").json()
        assert wait_for(client, later["id"], ("done", "failed"))["status"] == "done"
        kinds = [step["kind"] for step in client.get(f"/api/v1/runs/{later['id']}/steps").json()]
        assert "clarify.asked" not in kinds


def test_runs_can_be_cancelled_while_waiting_or_working(tmp_path, monkeypatch):
    from scour.fake import FakeBoardSource
    original = FakeBoardSource.collect

    def slow(self, query, place=None):
        time.sleep(0.5)
        return original(self, query, place)

    monkeypatch.setattr(FakeBoardSource, "collect", slow)
    with offline_client(tmp_path, monkeypatch) as client:
        register(client)
        paused = client.post("/api/v1/scouts", json={"role": "Engineer", "location_label": "Austin"}).json()["run"]
        wait_for(client, paused["id"])
        assert client.post(f"/api/v1/runs/{paused['id']}/cancel").status_code == 202
        assert client.get(f"/api/v1/runs/{paused['id']}").json()["status"] == "cancelled"
        assert client.post(f"/api/v1/runs/{paused['id']}/cancel").status_code == 409
        busy = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        wait_for(client, busy["id"], ("running",))
        client.post(f"/api/v1/runs/{busy['id']}/cancel")
        ended = wait_for(client, busy["id"], ("cancelled", "done", "failed"))
        assert ended["status"] == "cancelled" and ended["brief"] is None
        last = client.get(f"/api/v1/runs/{busy['id']}/steps").json()[-1]
        assert last["kind"] == "run.finished" and last["title"] == "Run cancelled"


def test_weekly_scouts_run_when_due_and_only_then(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    with offline_client(tmp_path, monkeypatch) as client:
        register(client)
        weekly = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru",
                                                     "schedule": "weekly", "run": False}).json()["scout"]
        client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Pune", "run": False})
        parked = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Mumbai",
                                                     "schedule": "weekly", "run": False}).json()["scout"]
        client.patch(f"/api/v1/scouts/{parked['id']}", json={"archived": True})
        service = client.app.state.runs
        first = service.run_due()
        assert len(first) == 1
        run = wait_for(client, first[0])
        assert run["status"] == "done" and run["trigger"] == "schedule" and run["scout_id"] == weekly["id"]
        steps = client.get(f"/api/v1/runs/{run['id']}/steps").json()
        assert steps[0]["kind"] == "run.scheduled" and steps[0]["title"] == "Weekly run started by the schedule."
        assert service.run_due() == []
        later = datetime.now(timezone.utc) + timedelta(days=7, minutes=1)
        second = service.run_due(at=later)
        assert len(second) == 1 and wait_for(client, second[0])["status"] == "done"
        assert client.patch(f"/api/v1/scouts/{weekly['id']}", json={"schedule": None}).json()["schedule"] is None
        assert service.run_due(at=later + timedelta(days=8)) == []
        assert client.patch(f"/api/v1/scouts/{weekly['id']}", json={"schedule": "daily"}).status_code == 422


def test_scheduled_runs_keep_web_searches_for_manual_runs(tmp_path, monkeypatch):
    from scour.db.models import Usage
    from scour.runs.service import SCHEDULE_WEB_RESERVE
    with offline_client(tmp_path, monkeypatch) as client:
        register(client)
        client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru", "schedule": "weekly",
                                            "run": False})
        sessions = client.app.state.sessions
        with sessions.begin() as session:
            session.add(Usage(id="spent", day=now()[:10], provider="serpapi", run_id=None, units=240 - SCHEDULE_WEB_RESERVE))
        run = wait_for(client, client.app.state.runs.run_due()[0])
        assert run["status"] == "done"
        steps = client.get(f"/api/v1/runs/{run['id']}/steps").json()
        assert "Web search is off for this run" in steps[0]["title"]
        assert not any(step["web_searches"] for step in steps)
        assert "Google Jobs" not in run["brief"]["checked"]


def test_the_scheduler_ticks_in_the_background(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        register(client)
        client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru", "schedule": "weekly",
                                            "run": False})
        client.app.state.runs.start_scheduler(0.05)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not client.get("/api/v1/runs").json():
            time.sleep(0.05)
        runs = client.get("/api/v1/runs").json()
        assert len(runs) == 1 and runs[0]["trigger"] == "schedule"


def test_app_starts_with_the_example_env_left_blank(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[2] / ".env.example"
    for line in example.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            monkeypatch.setenv(line.split("=", 1)[0], "")
    with offline_client(tmp_path, monkeypatch) as client:
        assert client.get("/api/v1/me").status_code == 401
