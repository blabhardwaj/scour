from collections import Counter
from types import SimpleNamespace

from scour.agent.graph import SearchPlan
from scour.agent.intake import Request
from scour.analysis.suggestions import suggest
from test_api_v1 import register
from test_runs import offline_client, wait_for


def brief(kept=20, paid=5, groups=(("Software Engineer", 12), ("Software Development Engineer", 6))):
    return SimpleNamespace(matched_postings=kept, pay_reported=paid,
                           title_groups=[SimpleNamespace(label=label, count=count) for label, count in groups])


def plan(**changes):
    return SearchPlan(**{"titles": ["Software Engineer"], "window_days": 30, "web_search": True, "rationale": "x",
                         "drafted_by": "model", **changes})


REQUEST = Request(role="Software Engineer", location="Bengaluru", seniority="senior", work_mode="remote")


def keys(found):
    return [(item.key, item.action) for item in found]


def test_second_title_group_is_offered_as_a_variant():
    found = suggest(brief(), plan(), REQUEST, Counter(), True)
    assert keys(found) == [("add_title_variant", {"titles": ["Software Engineer", "Software Development Engineer"]})]
    assert suggest(brief(), plan(titles=["Software Engineer", "SDE"]), REQUEST, Counter(), True) == []


def test_few_ads_suggest_a_wider_window_and_web_search():
    found = suggest(brief(kept=8, groups=()), plan(web_search=False), REQUEST, Counter(), True)
    assert keys(found) == [("widen_window", {"window_days": 60}), ("enable_web_search", {"web_search": True})]
    assert keys(suggest(brief(kept=8, groups=()), plan(window_days=90, web_search=False), REQUEST, Counter(), False)) == []


def test_a_preference_that_removed_more_than_half_can_be_dropped():
    found = suggest(brief(groups=()), plan(), REQUEST, Counter(seniority_mismatch=25, work_mode_mismatch=3), True)
    assert keys(found) == [("drop_preference", {"drop_preference": "seniority"})]
    assert "removed 25 ads" in found[0].text


def test_rare_pay_disclosure_is_flagged_without_an_action():
    found = suggest(brief(paid=1, groups=()), plan(), REQUEST, Counter(), True)
    assert keys(found) == [("pay_rarely_disclosed", None)]


def test_a_suggestion_rerun_records_its_trigger_and_applies_the_payload(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        register(client, "a@example.test")
        created = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru",
                                                      "work_mode": "remote"}).json()
        first = wait_for(client, created["run"]["id"])
        assert isinstance(first["suggestions"], list)
        payload = {"window_days": 60, "web_search": False, "drop_preference": "work_mode",
                   "from_suggestion": "widen_window"}
        again = client.post(f"/api/v1/scouts/{created['scout']['id']}/runs", json=payload).json()
        assert again["trigger"] == "suggestion"
        done = wait_for(client, again["id"])
        assert done["status"] == "done" and done["plan"]["window_days"] == 60 and done["plan"]["web_search"] is False
        drafted = next(step for step in client.get(f"/api/v1/runs/{again['id']}/steps").json()
                       if step["kind"] == "plan.drafted")
        assert "The run asked for 60 days, web search off." in drafted["reason"]
        assert client.get(f"/api/v1/scouts/{created['scout']['id']}").json()["work_mode"] == "remote"
        assert client.post(f"/api/v1/scouts/{created['scout']['id']}/runs",
                           json={"from_suggestion": "made_up"}).status_code == 422
