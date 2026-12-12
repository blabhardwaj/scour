from fastapi.testclient import TestClient
from langgraph.types import Command

from app import app
from intake import Request, build_graph
from jobs import JobPage, JobQuery, JobsError
from market_brief import build_brief
from research import ResearchResult


def test_resume_and_isolation():
    graph = build_graph()
    a = {"configurable": {"thread_id": "a"}}
    b = {"configurable": {"thread_id": "b"}}
    result = graph.invoke({"request": Request(role="Engineer", location="Texas")}, a)
    assert result["__interrupt__"]
    assert graph.invoke({"request": Request(role="Data Analyst", location="Bangalore")}, b)["status"] == "ready"
    assert graph.get_state(a).next == ("clarify",)
    resumed = graph.invoke(Command(resume={"role": "Civil engineer", "location": "Austin"}), a)
    assert resumed["status"] == "ready"
    assert resumed["request"].location == "Austin"
    assert resumed["question_history"] == [result["questions"]]
    assert resumed["history"] == [{"role": "Civil engineer", "location": "Austin"}]
    assert graph.get_state(b).values["request"].location == "Bangalore"


def test_vague_replies_stop():
    graph = build_graph()
    config = {"configurable": {"thread_id": "repeat"}}
    graph.invoke({"request": Request(role="Engineer", location="Texas")}, config)
    for status in ("clarify", "edit"):
        result = graph.invoke(Command(resume={"role": "unsure", "location": "any"}), config)
        assert result["status"] == status


def test_web_intake(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_DATA_DIR", str(tmp_path))
    query = JobQuery(country="us", title="Civil engineer", location="Austin", max_age_days=30, page=1, page_size=30)
    brief = build_brief(JobPage(query=query, provider_count=0, postings=[], skipped=0))
    mock_result = ResearchResult(
        window_days=30, matched=0, checked=["Sample"], board_errors={},
        detail_errors=0, with_pay=0, evidence=[], brief=brief,
    )
    monkeypatch.setattr("app.run_research", lambda request: mock_result)
    credentials = {"email": "manager@example.test", "password": "test password only"}
    with TestClient(app) as client:
        assert "Who are you hiring?" in client.get("/").text
        assert client.get("/assets/style.css").status_code == 200
        assert client.get("/assets/intake.js").status_code == 200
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
        assert direct["status"] == "ready"
        broad = client.post("/api/intakes", json={"role": "Engineer", "location": "Texas"}).json()
        assert broad["status"] == "clarify"
        search_url = f"/api/intakes/{broad['id']}"
        url = search_url + "/answers"
        values = {"role": "Civil engineer", "location": "Austin"}
        assert client.post(url, json={"pause_id": broad["pause_id"], "answers": {}}).status_code == 422
        answers = {"pause_id": broad["pause_id"], "answers": values}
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
        assert resolved.json()["request"] == values
        assert resolved.json()["status"] == "ready"
        assert client.post(url, json=answers).status_code == 409
        assert client.post(search_url + "/research").json()["matched"] == 0
        assert client.get(search_url + "/research").json()["checked"] == ["Sample"]
        saved_brief = client.get(search_url + "/research/export/json").json()

        def rate_limited(request):
            raise JobsError("Wait 12 seconds before trying again.", status_code=429, retry_after=12)

        monkeypatch.setattr("app.run_research", rate_limited)
        retry = client.post(search_url + "/research")
        assert retry.status_code == 429 and retry.headers["Retry-After"] == "12"
        assert client.get(search_url + "/research/export/json").json() == saved_brief
        monkeypatch.setattr("app.run_research", lambda request: mock_result)
        assert client.post(search_url + "/research").status_code == 200
        revised = client.put(search_url, json={**values, "location": "Dallas"})
        assert revised.status_code == 200
        assert revised.json()["id"] == broad["id"]
        assert revised.json()["request"]["location"] == "Dallas"
        assert client.get(search_url + "/research").json() is None
        scoped = client.post("/api/intakes", json={
            "role": "Civil engineer", "location": selected["label"], "place_id": selected["id"],
        })
        assert scoped.status_code == 200
        saved = next(item for item in client.get("/api/intakes").json() if item["id"] == scoped.json()["id"])
        assert saved["request"]["place_id"] == selected["id"]


def test_selected_region_allows_narrowing_to_a_city():
    graph = build_graph()
    config = {"configurable": {"thread_id": "choose-city"}}
    request = Request(role="Engineer", location="Texas, United States", place_id="4736286")
    initial = graph.invoke({"request": request}, config)
    assert set(initial["questions"]) == {"role", "location"}
    answers = {"role": "Civil engineer", "location": "Austin, Texas, United States", "place_id": "4671654"}
    resumed = graph.invoke(Command(resume=answers), config)
    assert resumed["request"].place_id == "4671654"
    assert resumed["question_history"] == [initial["questions"]]
    assert resumed["status"] == "ready"
