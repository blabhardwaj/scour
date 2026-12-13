from fastapi.testclient import TestClient
from langgraph.types import Command

from scour.agent.graph import build_graph
from scour.agent.intake import Request
from scour.sources import JobsError
from conftest import fake_deps


def graph():
    return build_graph(deps=fake_deps())


def test_resume_and_isolation():
    scout = graph()
    a = {"configurable": {"thread_id": "a"}}
    b = {"configurable": {"thread_id": "b"}}
    result = scout.invoke({"request": Request(role="Engineer", location="Texas")}, a)
    assert result["status"] == "clarify" and result["__interrupt__"]
    assert scout.invoke({"request": Request(role="Data Analyst", location="Bangalore")}, b)["status"] == "ready"
    assert scout.get_state(a).next == ("clarify",)
    resumed = scout.invoke(Command(resume={"role": "Civil engineer", "location": "Austin, Texas"}), a)
    assert resumed["status"] == "ready"
    assert resumed["request"].location == "Austin, Texas, United States"
    assert resumed["question_history"] == [result["questions"]]
    assert resumed["history"] == [{"role": "Civil engineer", "location": "Austin, Texas"}]
    assert scout.get_state(b).values["request"].location == "Bengaluru, Karnataka, India"


def test_vague_replies_stop():
    scout = graph()
    config = {"configurable": {"thread_id": "repeat"}}
    scout.invoke({"request": Request(role="Engineer", location="Texas")}, config)
    for status in ("clarify", "edit"):
        result = scout.invoke(Command(resume={"role": "unsure", "location": "any"}), config)
        assert result["status"] == status


def test_selected_region_allows_narrowing_to_a_city():
    scout = graph()
    config = {"configurable": {"thread_id": "choose-city"}}
    request = Request(role="Engineer", location="Texas, United States", place_id="4736286")
    initial = scout.invoke({"request": request}, config)
    assert set(initial["questions"]) == {"role", "location"}
    answers = {"role": "Civil engineer", "location": "Austin, Texas, United States", "place_id": "4671654"}
    resumed = scout.invoke(Command(resume=answers), config)
    assert resumed["request"].place_id == "4671654"
    assert resumed["question_history"] == [initial["questions"]]
    assert resumed["status"] == "ready"


def test_jobs_error_type_is_shared():
    assert issubclass(JobsError, Exception)


def test_dashboard_build_is_served_with_a_page_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_DATA_DIR", str(tmp_path / "data"))
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root>dashboard</div>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("nope")
    monkeypatch.setattr("scour.api.main.DIST", dist)
    from scour.api.main import app
    with TestClient(app) as client:
        assert "dashboard" in client.get("/").text
        assert "dashboard" in client.get("/scouts/abc").text
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/api/v1/nothing").status_code == 404
        assert "nope" not in client.get("/..%2Fsecret.txt").text
        assert client.get("/api/intakes").status_code == 404
