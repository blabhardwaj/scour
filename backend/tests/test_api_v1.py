from test_runs import offline_client, wait_for

PASSWORD = "offline password"


def register(client, email):
    response = client.post("/api/v1/auth/register", json={"name": "A", "email": email, "password": PASSWORD})
    assert response.status_code == 201
    return response.json()


def first_scout(client):
    created = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()
    return created["scout"], wait_for(client, created["run"]["id"])


def paused_run(client):
    created = client.post("/api/v1/scouts", json={"role": "Engineer", "location_label": "Bengaluru"}).json()
    return wait_for(client, created["run"]["id"])


def owned_requests(scout_id, run_id, other_id, pause_id, webhook_id):
    return {
        ("DELETE", "/api/v1/webhooks/{webhook_id}"): ("DELETE", f"/api/v1/webhooks/{webhook_id}", None),
        ("GET", "/api/v1/scouts/{scout_id}"): ("GET", f"/api/v1/scouts/{scout_id}", None),
        ("PATCH", "/api/v1/scouts/{scout_id}"): ("PATCH", f"/api/v1/scouts/{scout_id}", {"archived": True}),
        ("POST", "/api/v1/scouts/{scout_id}/runs"): ("POST", f"/api/v1/scouts/{scout_id}/runs", None),
        ("GET", "/api/v1/scouts/{scout_id}/runs"): ("GET", f"/api/v1/scouts/{scout_id}/runs", None),
        ("GET", "/api/v1/runs/{run_id}"): ("GET", f"/api/v1/runs/{run_id}", None),
        ("GET", "/api/v1/runs/{run_id}/steps"): ("GET", f"/api/v1/runs/{run_id}/steps", None),
        ("GET", "/api/v1/runs/{run_id}/postings"): ("GET", f"/api/v1/runs/{run_id}/postings", None),
        ("GET", "/api/v1/runs/{run_id}/events"): ("GET", f"/api/v1/runs/{run_id}/events", None),
        ("GET", "/api/v1/runs/{run_id}/brief.json"): ("GET", f"/api/v1/runs/{run_id}/brief.json", None),
        ("GET", "/api/v1/runs/{run_id}/brief.md"): ("GET", f"/api/v1/runs/{run_id}/brief.md", None),
        ("GET", "/api/v1/runs/compare"): ("GET", f"/api/v1/runs/compare?a={run_id}&b={other_id}", None),
        ("POST", "/api/v1/runs/{run_id}/answers"): ("POST", f"/api/v1/runs/{other_id}/answers",
                                                    {"pause_id": pause_id, "answers": {"role": "Analyst"}}),
        ("POST", "/api/v1/runs/{run_id}/cancel"): ("POST", f"/api/v1/runs/{other_id}/cancel", None),
    }


OPEN = {("POST", "/api/v1/auth/register"), ("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/logout")}
LISTS = {("GET", "/api/v1/scouts"), ("POST", "/api/v1/scouts"), ("GET", "/api/v1/inbox"),
         ("GET", "/api/v1/health/sources"), ("GET", "/api/v1/me"), ("PATCH", "/api/v1/me"),
         ("GET", "/api/v1/places"), ("GET", "/api/v1/runs"), ("GET", "/api/v1/webhooks"), ("POST", "/api/v1/webhooks")}


def v1_routes(client):
    schema = client.get("/openapi.json").json()
    return {(method.upper(), path) for path, item in schema["paths"].items() if path.startswith("/api/v1")
            for method in item}


def test_openapi_lists_every_v1_route_and_each_one_checks_ownership(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_WEBHOOK_ALLOW_PRIVATE", "1")
    with offline_client(tmp_path, monkeypatch) as client:
        register(client, "a@example.test")
        scout, run = first_scout(client)
        paused = paused_run(client)
        hook = client.post("/api/v1/webhooks", json={"url": "http://127.0.0.1:9/hook"}).json()
        client.post("/api/v1/auth/logout")
        routes = v1_routes(client)
        owned = owned_requests(scout["id"], run["id"], paused["id"], paused["pause"]["id"], hook["id"])
        assert routes == set(owned) | OPEN | LISTS
        for method, path, body in owned.values():
            assert client.request(method, path, json=body).status_code == 401, path
        for method, path in LISTS:
            assert client.request(method, path, json={"require_plan_approval": True}).status_code == 401, path
        register(client, "b@example.test")
        for method, path, body in owned.values():
            response = client.request(method, path, json=body)
            assert response.status_code == 404, (path, response.status_code)
        assert client.get("/api/v1/scouts").json() == []
        assert client.get("/api/v1/inbox").json() == []
        assert client.get("/api/v1/health/sources").json()["failed_runs"] == []
        client.post("/api/v1/auth/logout")
        assert client.post("/api/v1/auth/login", json={"email": "a@example.test", "password": PASSWORD}).status_code == 200
        assert client.get(f"/api/v1/scouts/{scout['id']}").json()["archived"] is False
        assert client.get(f"/api/v1/runs/{paused['id']}").json()["status"] == "needs_input"
        assert [item["id"] for item in client.get("/api/v1/webhooks").json()] == [hook["id"]]


def test_scouts_list_detail_and_edit(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        register(client, "a@example.test")
        scout, run = first_scout(client)
        paused = paused_run(client)
        listed = client.get("/api/v1/scouts").json()
        assert [item["role"] for item in listed] == ["Engineer", "Data analyst"]
        summary = listed[1]["latest_run"]
        brief = run["brief"]["brief"]
        assert summary["id"] == run["id"] and summary["status"] == "done" and summary["needs_input"] is False
        assert summary["ads"] == brief["matched_postings"] and summary["outlook"] == brief["hiring_outlook"]
        assert summary["pay_band"] == brief["pay_band"] and summary["last_run"] == run["finished"]
        assert listed[0]["latest_run"]["needs_input"] is True
        assert listed[1]["history"] == [brief["matched_postings"]] and listed[0]["history"] == []
        assert "model" in listed[1]["ribbon"] and set(listed[1]["ribbon"]) <= {"model", "rule", "user", "blocked"}
        assert summary["pay_reported"] == brief["pay_reported"] and summary["finished"] == run["finished"]
        assert client.get("/api/v1/places?q=Bengaluru").json()[0]["label"] == "Bengaluru, Karnataka, India"
        assert [item["role"] for item in client.get("/api/v1/scouts?status=needs_input").json()] == ["Engineer"]
        assert [item["role"] for item in client.get("/api/v1/scouts?q=analyst").json()] == ["Data analyst"]
        assert client.get("/api/v1/scouts?status=maybe").status_code == 422
        detail = client.get(f"/api/v1/scouts/{scout['id']}").json()
        assert [item["id"] for item in detail["runs"]] == [run["id"]] and detail["runs"][0]["summary"]["ads"]
        edited = client.patch(f"/api/v1/scouts/{scout['id']}", json={"location_label": "Pune", "work_mode": "remote"})
        assert edited.json()["location_label"] == "Pune" and edited.json()["place_id"] is None
        assert client.patch(f"/api/v1/scouts/{scout['id']}", json={"role": None}).status_code == 422
        assert client.patch(f"/api/v1/scouts/{scout['id']}", json={"archived": True}).json()["archived"] is True
        assert [item["role"] for item in client.get("/api/v1/scouts").json()] == ["Engineer"]
        assert [item["role"] for item in client.get("/api/v1/scouts?status=archived").json()] == ["Data analyst"]
        assert client.post(f"/api/v1/scouts/{scout['id']}/runs").status_code == 409
        inbox = client.get("/api/v1/inbox").json()
        assert [item["run"]["id"] for item in inbox] == [paused["id"]] and inbox[0]["pause"]["kind"] == "clarify"


def test_brief_exports_compare_and_health(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        register(client, "a@example.test")
        scout, run = first_scout(client)
        again = wait_for(client, client.post(f"/api/v1/scouts/{scout['id']}/runs").json()["id"])
        assert run["changes"] is None
        changed = again["changes"]
        assert changed["previous_run_id"] == run["id"] and changed["previous_number"] == 1
        assert changed["ads_before"] == run["brief"]["brief"]["matched_postings"] == changed["ads_after"]
        assert changed["skills_kept"] and changed["skills_added"] == []
        exported = client.get(f"/api/v1/runs/{run['id']}/brief.json").json()
        assert exported["run_id"] == run["id"] and exported["schema_version"] == 1
        assert exported["brief"] == run["brief"]["brief"] and exported["claims"]["demand.ads"]["value"] == exported["brief"]["matched_postings"]
        text = client.get(f"/api/v1/runs/{run['id']}/brief.md")
        assert text.headers["content-type"].startswith("text/markdown") and "Data analyst" in text.text
        assert "attachment" in text.headers["content-disposition"]
        paused = paused_run(client)
        assert client.get(f"/api/v1/runs/{paused['id']}/brief.json").status_code == 404
        compared = client.get(f"/api/v1/runs/compare?a={run['id']}&b={again['id']}").json()
        assert compared["a"]["run"]["id"] == run["id"] and compared["b"]["summary"]["status"] == "done"
        assert {row["key"] for row in compared["rows"]} >= {"demand.ads", "outlook"}
        assert all(row["a"] and row["b"] for row in compared["rows"] if row["key"] == "demand.ads")
        health = client.get("/api/v1/health/sources").json()
        assert health["serpapi_searches_this_month"] > 0 and health["groq_tokens_today"] > 0
        assert health["failed_runs"] == []
        boards = {row["board"]: row for row in health["sources"]}
        assert boards and all(row["last_ok"] and row["last_error"] is None for row in boards.values())
        assert {row["source"] for row in health["sources"]} <= {"Ashby", "Greenhouse", "Lever", "Google Jobs"}
        assert health["days"] and all(row["ok"] > 0 for row in health["days"])


def test_sign_up_cookie_and_scout_input_checks(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        response = client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test", "password": PASSWORD})
        assert "HttpOnly" in response.headers["set-cookie"]
        austin = client.get("/api/v1/places?q=Austin").json()[0]
        assert austin["label"] == "Austin, Texas, United States"
        assert client.post("/api/v1/scouts", json={"role": " ", "location_label": "Texas"}).status_code == 422
        wrong = {"role": "Civil engineer", "location_label": "Austin, Minnesota, United States", "place_id": austin["id"]}
        assert client.post("/api/v1/scouts", json={**wrong, "run": False}).status_code == 422
        assert client.get("/api/v1/scouts").json() == []
        scoped = client.post("/api/v1/scouts", json={"role": "Civil engineer", "location_label": austin["label"],
                                                     "place_id": austin["id"], "run": False})
        assert scoped.status_code == 201 and scoped.json()["scout"]["place_id"] == austin["id"]
        client.post("/api/v1/auth/logout")
        assert client.get("/api/v1/scouts").status_code == 401
        client.post("/api/v1/auth/login", json={"email": "a@example.test", "password": PASSWORD})
        assert [item["role"] for item in client.get("/api/v1/scouts").json()] == ["Civil engineer"]
        scout_url = f"/api/v1/scouts/{scoped.json()['scout']['id']}"
        assert client.patch(scout_url, json={"location_label": "Dallas", "place_id": austin["id"]}).status_code == 422
        assert client.patch(scout_url, json={"role": "  "}).status_code == 422
        assert client.get(scout_url).json()["location_label"] == austin["label"]


def test_runs_list_spans_scouts_with_spend_and_only_shows_your_own(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        register(client, "a@example.test")
        scout, done = first_scout(client)
        paused = paused_run(client)
        runs = client.get("/api/v1/runs").json()
        assert [run["id"] for run in runs] == [paused["id"], done["id"]]
        first = runs[1]
        assert first["role"] == "Data analyst" and first["summary"]["ads"] == done["brief"]["brief"]["matched_postings"]
        assert first["tokens"] > 0 and first["web_searches"] > 0 and first["steps"] > 5
        assert [run["id"] for run in client.get("/api/v1/runs?status=needs_input").json()] == [paused["id"]]
        assert len(client.get("/api/v1/runs?limit=1").json()) == 1
        assert client.get("/api/v1/runs?status=maybe").status_code == 422
        client.post("/api/v1/auth/logout")
        register(client, "b@example.test")
        assert client.get("/api/v1/runs").json() == []
