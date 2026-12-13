from fastapi.testclient import TestClient
from langgraph.types import Command

from scour.agent.graph import build_graph
from scour.agent.intake import Request
from scour.sources import JobsError
from conftest import FakeBoards, fake_deps, posting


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


def test_web_intake(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GROQ_API_KEY", "test")
    boards = FakeBoards([posting(i, title="Civil engineer", location="Austin, TX") for i in range(16)])
    monkeypatch.setattr("scour.api.main.DEPS", fake_deps(None, boards))
    from scour.api.main import app
    credentials = {"email": "manager@example.test", "password": "test password only"}
    with TestClient(app) as client:
        assert "Who are you hiring?" in client.get("/legacy").text
        assert client.get("/legacy/assets/style.css").status_code == 200
        assert client.get("/legacy/assets/intake.js").status_code == 200
        assert client.get("/api/intakes").status_code == 401
        registration = client.post("/api/register", json={**credentials, "name": "Hiring manager"})
        assert registration.status_code == 201
        assert "HttpOnly" in registration.headers["set-cookie"]
        suggestions = client.get("/api/locations", params={"q": "Austin"}).json()
        selected = suggestions[0]
        assert selected["label"] == "Austin, Texas, United States"
        assert client.post("/api/intakes", json={
            "role": "Civil engineer", "location": "Austin, Minnesota, United States", "place_id": selected["id"],
        }).status_code == 422
        assert client.post("/api/intakes", json={"role": " ", "location": "Texas"}).status_code == 422
        direct = client.post("/api/intakes", json={"role": "Data analyst", "location": "Bengaluru"}).json()
        assert direct["status"] == "ready" and direct["plan"]["titles"] == ["Data analyst"]
        broad = client.post("/api/intakes", json={"role": "Engineer", "location": "Texas"}).json()
        assert broad["status"] == "clarify" and broad["plan"] is None
        search_url = f"/api/intakes/{broad['id']}"
        url = search_url + "/answers"
        values = {"role": "Civil engineer", "location": "Austin, Texas, United States"}
        assert client.post(url, json={"pause_id": broad["pause_id"], "answers": {}}).status_code == 422
        answers = {"pause_id": broad["pause_id"], "answers": values, "place_id": selected["id"]}
        assert client.post(search_url + "/research").status_code == 409
        assert client.post("/api/logout").status_code == 200
        assert client.get("/api/intakes").status_code == 401
        assert client.post("/api/register", json={
            **credentials, "email": "other@example.test", "name": "Other",
        }).status_code == 201
        assert client.get("/api/intakes").json() == []
        assert client.post(url, json=answers).status_code == 404
        assert client.patch(search_url, json={"archived": True}).status_code == 404
        assert client.get(search_url + "/research").status_code == 404
        assert client.post(search_url + "/research").status_code == 404

    with TestClient(app) as client:
        assert client.post("/api/login", json=credentials).status_code == 200
        items = client.get("/api/intakes").json()
        assert {item["id"] for item in items} == {direct["id"], broad["id"]}
        assert client.patch(search_url, json={"archived": True}).status_code == 200
        assert client.post(url, json=answers).status_code == 409
        assert client.post(search_url + "/research").status_code == 409
        assert client.patch(search_url, json={"archived": False}).status_code == 200
        resolved = client.post(url, json=answers)
        assert resolved.status_code == 200
        assert resolved.json()["request"] == {**values, "place_id": selected["id"]}
        assert resolved.json()["status"] == "ready"
        assert client.post(url, json=answers).status_code == 409
        first = client.post(search_url + "/research")
        assert first.status_code == 200 and first.json()["matched"] == 16
        assert client.get(search_url + "/research").json()["checked"] == ["Fake"]
        saved_brief = client.get(search_url + "/research/export/json").json()
        assert saved_brief["brief"]["hiring_outlook"] in {"Favourable", "Competitive", "Hard to fill"}
        assert "## Posting evidence" in client.get(search_url + "/research/export/md").text

        boards.fail = "HTTP 429"
        retry = client.post(search_url + "/research")
        assert retry.status_code == 429
        assert client.get(search_url + "/research/export/json").json() == saved_brief
        boards.fail = None
        edited = client.post(search_url + "/research", json={"titles": ["Civil engineer", "Site engineer"]})
        assert edited.status_code == 200 and edited.json()["plan"]["titles"] == ["Civil engineer", "Site engineer"]
        revised = client.put(search_url, json={**values, "location": "Dallas"})
        assert revised.status_code == 200
        assert revised.json()["id"] == broad["id"]
        assert revised.json()["request"]["location"] == "Dallas"
        assert revised.json()["status"] == "clarify" and set(revised.json()["questions"]) == {"location"}
        assert client.get(search_url + "/research").json() is None
        scoped = client.post("/api/intakes", json={
            "role": "Civil engineer", "location": selected["label"], "place_id": selected["id"],
        })
        assert scoped.status_code == 200
        saved = next(item for item in client.get("/api/intakes").json() if item["id"] == scoped.json()["id"])
        assert saved["request"]["place_id"] == selected["id"]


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
        assert "Who are you hiring?" in client.get("/legacy").text
