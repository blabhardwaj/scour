from datetime import datetime, timedelta, timezone

import httpx
from langgraph.types import Command

from scour.agent.graph import build_graph
from scour.agent.intake import Request
from scour.sources import Ashby, FATES, search_boards
from scour.sources import ashby
from scour.trace.ledger import funnel
from scour.trace.recorder import MemoryRecorder
from conftest import FakeBoards, FakeModel, fake_deps, posting
from test_providers import listing, query


def test_boards_report_why_each_ad_was_dropped(monkeypatch):
    monkeypatch.setattr(ashby, "EMPLOYERS", {"sample": "Sample"})
    old = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()

    def handle(request):
        return httpx.Response(200, json={"jobs": [
            listing(),
            listing(title="Product Designer", jobUrl="https://jobs.ashbyhq.com/test/1"),
            listing(location="Chicago", address={}, jobUrl="https://jobs.ashbyhq.com/test/2"),
            listing(publishedAt=old, jobUrl="https://jobs.ashbyhq.com/test/3"),
            listing(publishedAt="yesterday", jobUrl="https://jobs.ashbyhq.com/test/4"),
            listing(title="Chef", location="Chicago", address={}, jobUrl="https://jobs.ashbyhq.com/test/5"),
        ]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        page = search_boards(query(), [Ashby(client)])
    assert len(page.postings) == 1 and page.skipped == 1
    fates = {item.fate: item for item in page.dropped}
    assert sorted(fates) == ["location_mismatch", "title_mismatch", "too_old", "unparseable"]
    assert fates["title_mismatch"].reason == "Title 'Product Designer' lacks 'engineer software'"
    assert fates["location_mismatch"].reason == "Location 'Chicago' is not Austin, TX"
    assert fates["too_old"].reason == "Posted 45 days ago; window 30"
    assert fates["unparseable"].title == "Senior Software Engineer"


def test_run_ledger_covers_duplicates_and_preferences_and_the_funnel_adds_up():
    recorder = MemoryRecorder()
    config = {"configurable": {"thread_id": "ledger", "recorder": recorder}}
    ads = [posting(1), posting(2), posting(3, company="Employer 1"),
           posting(4, title="Senior Data analyst"),
           posting(5, snippet="Fully on-site role using SQL."),
           *[posting(10 + i) for i in range(12)]]
    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"}})
    graph = build_graph(deps=fake_deps(model, FakeBoards(ads)))
    request = Request(role="Data analyst", location="Bengaluru, Karnataka, India", place_id="1277333",
                      seniority="entry", work_mode="remote")
    graph.invoke({"request": request}, config)
    graph.invoke(Command(resume={"approved": True, "titles": None}), config)
    rows = {row["provider_id"]: row for row in recorder.postings}
    assert rows["greenhouse:3"]["fate"] == "duplicate" and rows["greenhouse:3"]["duplicate_of"] == rows["greenhouse:1"]["id"]
    assert rows["greenhouse:4"]["fate"] == "seniority_mismatch"
    assert rows["greenhouse:4"]["fate_reason"] == "Title says senior; scout asks for entry"
    assert rows["greenhouse:5"]["fate"] == "work_mode_mismatch"
    assert rows["greenhouse:5"]["fate_reason"] == "On-site; scout asks for remote"
    assert all(row["found_by_step"] for row in rows.values())
    counts = recorder.fate_counts()
    kept = counts["kept"]
    assert kept == graph.get_state(config).values["result"].matched == 14
    stages = funnel(counts, 14)
    assert stages[0]["count"] == sum(counts.values())
    assert stages[-2] == {"stage": "unique", "count": kept}
    applied = next(step for step in recorder.steps if step["kind"] == "filter.applied")
    assert applied["output"]["dropped"] == {"duplicate": 1, "seniority_mismatch": 1, "work_mode_mismatch": 1}


def test_dropped_ads_beyond_the_limit_are_counted_not_stored():
    recorder = MemoryRecorder()
    recorder.ledger([{"provider_id": str(i), "fate": "title_mismatch"} for i in range(600)])
    recorder.ledger([{"provider_id": "k", "fate": "kept"}])
    assert len(recorder.postings) == 501
    assert recorder.fate_counts() == {"title_mismatch": 600, "kept": 1}
    stages = funnel(recorder.fate_counts())
    assert [stage["count"] for stage in stages] == [601, 1, 1, 1, 1, 1, 0]
    assert set(FATES) >= set(recorder.fate_counts())


def test_board_health_upsert_keeps_the_last_good_check_across_runs(tmp_path):
    from scour.db.models import SourceStatus
    from scour.db.session import engine_for, sessions_for, upgrade
    from scour.trace.recorder import TraceRecorder
    upgrade(tmp_path / "health.db")
    sessions = sessions_for(engine_for(tmp_path / "health.db"))
    first, second = TraceRecorder(sessions, "run-a"), TraceRecorder(sessions, "run-b")
    first.sources([("Lever", "Palantir", None)])
    second.sources([("Lever", "Palantir", "HTTP 503"), ("Lever", "Palantir", "HTTP 503")])
    with sessions() as session:
        row = session.get(SourceStatus, ("Lever", "Palantir"))
    assert row.last_ok and row.last_error == "HTTP 503" and row.last_checked >= row.last_ok
