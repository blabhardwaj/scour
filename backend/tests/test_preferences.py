from langgraph.types import Command

from scour.agent.graph import build_graph
from scour.agent.intake import Request
from scour.sources.base import stated_mode
from scour.trace.ledger import seniority_of, work_mode_of
from scour.trace.recorder import MemoryRecorder
from conftest import FakeBoards, FakeModel, fake_deps, posting


def test_seniority_comes_from_title_words_then_years_of_experience():
    assert seniority_of("Senior Data analyst") == "senior"
    assert seniority_of("Data analyst", "Requires 5+ years of experience with SQL.") == "senior"
    assert seniority_of("Data analyst", "0-2 years experience in analytics.") == "entry"
    assert seniority_of("Data analyst", "Experience: 3 yrs in reporting.") == "mid"
    assert seniority_of("Data analyst", "12 years of relevant experience.") == "lead"
    assert seniority_of("Data analyst", "We were founded 10 years ago.") is None
    assert seniority_of("Junior Data analyst", "8+ years of experience") == "entry"


def test_work_mode_prefers_what_the_source_states():
    assert work_mode_of(posting(1, snippet="This is not a remote role.")) == "onsite"
    assert work_mode_of(posting(1, snippet="We follow a hybrid work model.")) == "hybrid"
    assert work_mode_of(posting(1, snippet="We sell hybrid cloud tools.")) is None
    assert work_mode_of(posting(1, snippet="Fully remote team.")) == "remote"
    assert work_mode_of(posting(1, title="Data analyst (Remote)", snippet="Work from the office.")) == "remote"
    assert work_mode_of(posting(1, snippet="Fully on-site.").model_copy(update={"work_mode": "remote"})) == "remote"
    assert [stated_mode(value) for value in ("OnSite", "Hybrid", "remote", "unspecified", None)] == [
        "onsite", "hybrid", "remote", None, None]


def test_senior_remote_scout_drops_onsite_and_junior_ads_and_keeps_unknowns():
    recorder = MemoryRecorder()
    config = {"configurable": {"thread_id": "preferences", "recorder": recorder}}
    ads = [posting(1, title="Junior Data analyst", snippet="Remote role using SQL."),
           posting(2, snippet="Fully on-site role using SQL."),
           posting(3, snippet="Needs 1 year of experience. Remote-first team."),
           posting(4, snippet="SQL and Python. 6+ years of experience. Fully remote."),
           *[posting(10 + i, snippet="SQL and Python.") for i in range(14)]]
    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"}})
    graph = build_graph(deps=fake_deps(model, FakeBoards(ads)))
    request = Request(role="Data analyst", location="Bengaluru, Karnataka, India", place_id="1277333",
                      seniority="senior", work_mode="remote")
    graph.invoke({"request": request}, config)
    graph.invoke(Command(resume={"approved": True, "titles": None}), config)
    rows = {row["provider_id"]: row for row in recorder.postings}
    assert (rows["greenhouse:1"]["fate"], rows["greenhouse:1"]["fate_reason"]) == (
        "seniority_mismatch", "Title says entry; scout asks for senior")
    assert (rows["greenhouse:2"]["fate"], rows["greenhouse:2"]["fate_reason"]) == (
        "work_mode_mismatch", "On-site; scout asks for remote")
    assert (rows["greenhouse:3"]["fate"], rows["greenhouse:3"]["fate_reason"]) == (
        "seniority_mismatch", "Asks for 1+ years (entry); scout asks for senior")
    assert rows["greenhouse:4"]["fate"] == "kept" and rows["greenhouse:4"]["seniority"] == "senior"
    assert all(rows[f"greenhouse:{10 + i}"]["fate"] == "kept" for i in range(14))
    applied = next(step for step in recorder.steps if step["kind"] == "filter.applied")
    assert applied["output"]["unknown"] == {"seniority": 14, "work_mode": 14}
    brief = graph.get_state(config).values["result"].brief
    assert "14 kept ads did not state the seniority, so they were kept." in brief.notes
    assert "14 kept ads did not state the work mode, so they were kept." in brief.notes
