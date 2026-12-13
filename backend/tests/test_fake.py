from test_runs import offline_client, wait_for


def test_offline_mode_runs_a_full_search_without_keys(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "Demo", "email": "demo@example.test", "password": "offline password"})
        broad = client.post("/api/v1/scouts", json={"role": "Engineer", "location_label": "Austin"}).json()
        waiting = wait_for(client, broad["run"]["id"])
        assert waiting["status"] == "needs_input" and "role" in waiting["pause"]["questions"]
        direct = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()
        run = wait_for(client, direct["run"]["id"])
        assert run["status"] == "done", run["error_message"]
        assert run["plan"]["drafted_by"] == "model"
        result = run["brief"]
        assert result["matched"] >= 15 and "Google Jobs" in result["checked"]
        assert {call["chosen_by"] for call in result["calls"]} == {"model"}
        brief = client.get(f"/api/v1/runs/{run['id']}/brief.json").json()["brief"]
        assert brief["hiring_outlook"] in {"Favourable", "Competitive", "Hard to fill"}
        assert brief["written_by"] == "model"
        assert brief["skills"] and brief["recommended_skills"]
