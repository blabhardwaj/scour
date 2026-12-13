from fastapi.testclient import TestClient

from scour.fake import offline_deps


def test_offline_mode_runs_a_full_search_without_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SCOUR_FAKE_SOURCES", "1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr("scour.api.main.DEPS", offline_deps())
    from scour.api.main import app
    with TestClient(app) as client:
        client.post("/api/register", json={"name": "Demo", "email": "demo@example.test", "password": "offline password"})
        broad = client.post("/api/intakes", json={"role": "Engineer", "location": "Austin"}).json()
        assert broad["status"] == "clarify" and "role" in broad["questions"]
        direct = client.post("/api/intakes", json={"role": "Data analyst", "location": "Bengaluru"}).json()
        assert direct["status"] == "ready" and direct["plan"]["drafted_by"] == "model"
        result = client.post(f"/api/intakes/{direct['id']}/research")
        assert result.status_code == 200, result.text
        body = result.json()
        assert body["matched"] >= 15
        assert "Google Jobs" in body["checked"]
        assert {call["chosen_by"] for call in body["calls"]} == {"model"}
        brief = client.get(f"/api/intakes/{direct['id']}/research/export/json").json()["brief"]
        assert brief["hiring_outlook"] in {"Favourable", "Competitive", "Hard to fill"}
        assert brief["written_by"] == "model"
        assert brief["skills"] and brief["recommended_skills"]
