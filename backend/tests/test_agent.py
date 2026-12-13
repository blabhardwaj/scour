import httpx
from groq import APITimeoutError, RateLimitError
import pytest
from langgraph.types import Command

from scour.agent.graph import MAX_WEB_CALLS, build_graph, groq_failure, run_search
from scour.agent.intake import Request
from scour.sources import JobPage, JobsError
from scour.trace.recorder import MemoryRecorder
from conftest import FakeBoards, FakeModel, NOW, fake_deps, posting

BENGALURU = Request(role="Data analyst", location="Bengaluru, Karnataka, India", place_id="1277333")
CONFIG = {"configurable": {"thread_id": "t"}}


def start(deps, request=BENGALURU):
    graph = build_graph(deps=deps)
    state = graph.invoke({"request": request}, CONFIG)
    return graph, state


def resume(graph, titles=None):
    graph.invoke(Command(resume={"approved": True, "titles": titles}), CONFIG)
    return graph.get_state(CONFIG).values


def test_clear_request_skips_clarification_and_pauses_for_plan_approval():
    model = FakeModel(structured={
        "Clarity": {"role_question": "", "location_question": ""},
        "PlanDraft": {"title_variants": ["Business data analyst", "Marketing manager"], "use_web_search": False,
                      "rationale": "Analyst titles vary."},
    })
    graph, state = start(fake_deps(model))
    assert state["status"] == "ready"
    pause = state["__interrupt__"][0].value
    assert pause["kind"] == "plan"
    assert pause["plan"]["titles"] == ["Data analyst", "Business data analyst"]
    assert graph.get_state(CONFIG).next == ("review",)


def test_model_chooses_calls_and_invalid_ones_are_rejected_and_logged():
    boards = FakeBoards([posting(i) for i in range(20)])
    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"}},
                      tool_rounds=[[("search_company_boards", {"title": "Data analyst", "max_age_days": 30}),
                                    ("search_company_boards", {"title": "Chef", "max_age_days": 30}),
                                    ("search_company_boards", {"title": "Data analyst", "max_age_days": 365}),
                                    ("search_web_jobs", {"title": "Data analyst", "page": 1})]])
    graph, _ = start(fake_deps(model, boards))
    values = resume(graph)
    calls = values["calls"]
    errors = sorted(call.error for call in calls if call.error)
    assert errors == ["Rejected: invalid arguments.", "Rejected: title not in the approved plan.",
                      "Rejected: tool not available."]
    accepted = [call for call in calls if not call.error]
    assert len(accepted) == 1 and accepted[0].chosen_by == "model" and accepted[0].new == 20
    assert values["round"] == 0
    assert values["result"].matched == 20
    assert values["result"].brief.hiring_outlook in {"Favourable", "Competitive", "Hard to fill"}


def test_too_few_postings_broadens_at_most_twice_then_continues_and_says_so():
    boards = FakeBoards([posting(1, days=2), posting(2, days=45), posting(3, days=80)])
    graph, _ = start(fake_deps(None, boards))
    values = resume(graph)
    assert values["round"] == 2
    assert values["plan"].window_days == 90
    assert values["approved_plan"].window_days == 30
    windows = [call.window_days for call in values["calls"] if not call.error]
    assert windows == [30, 60, 90]
    brief = values["result"].brief
    assert brief.matched_postings == 3
    assert brief.hiring_outlook == "Favourable" and brief.outlook_confidence == "Low"
    assert any("Broadening round 2" in note for note in brief.notes)
    assert any("fewer postings than planned" in note for note in brief.notes)


def test_model_broadening_adds_titles_that_keep_the_profession():
    boards = FakeBoards([posting(1)] + [posting(i, title="Business analyst") for i in range(2, 30)])
    model = FakeModel(structured={
        "PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"},
        "Broadening": [{"action": "add_titles", "new_titles": ["Business analyst", "Accountant"], "window_days": 30,
                        "reason": "Analyst roles use other titles."}],
    }, tool_rounds=[[("search_company_boards", {"title": "Data analyst", "max_age_days": 30})],
                    [("search_company_boards", {"title": "Business analyst", "max_age_days": 30})]])
    graph, _ = start(fake_deps(model, boards))
    values = resume(graph)
    assert values["plan"].titles == ["Data analyst", "Business analyst"]
    assert values["round"] == 1
    assert values["result"].matched == 29


def test_broadening_can_turn_on_web_search_when_the_plan_left_it_off(monkeypatch):
    monkeypatch.setenv("SERPAPI_API_KEY", "test-key")

    class Web:
        def search(self, query, place, token=None, now=None):
            postings = [posting(200 + i, source="Google Jobs") for i in range(20)]
            return JobPage(query=query, postings=postings, boards_checked=["Google Jobs"])

    model = FakeModel(structured={
        "PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "Boards cover tech roles."},
        "Broadening": [{"action": "enable_web_search", "new_titles": [], "window_days": 30,
                        "reason": "Boards found few ads."}],
    }, tool_rounds=[[("search_company_boards", {"title": "Data analyst", "max_age_days": 30}),
                     ("search_web_jobs", {"title": "Data analyst", "page": 1})],
                    [("search_web_jobs", {"title": "Data analyst", "page": 1})]])
    graph, _ = start(fake_deps(model, FakeBoards([posting(1)]), Web()))
    values = resume(graph)
    assert values["plan"].web_search is True and values["result"].matched == 21
    assert model.bound == [["search_company_boards"], ["search_company_boards", "search_web_jobs"]]
    assert any("Turned on web search: Boards found few ads." in note for note in values["result"].brief.notes)
    errors = [call.error for call in values["calls"] if call.error]
    assert errors == ["Rejected: tool not available."]


def test_web_search_is_bound_only_when_configured_and_budgeted():
    class Web:
        def __init__(self):
            self.calls = 0

        def search(self, query, place, token=None, now=None):
            self.calls += 1
            postings = [posting(100 + self.calls * 10 + i, source="Google Jobs") for i in range(3)]
            return JobPage(query=query, postings=postings, boards_checked=["Google Jobs"], next_page="next")

    web = Web()
    calls = [("search_web_jobs", {"title": "Data analyst", "page": page}) for page in (1, 2, 3)]
    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": True, "rationale": "x"}},
                      tool_rounds=[calls, calls, calls])
    graph, _ = start(fake_deps(model, FakeBoards([]), web))
    values = resume(graph)
    assert model.bound[0] == ["search_company_boards", "search_web_jobs"]
    assert web.calls == 3
    assert any(call.error and call.error.startswith("Rejected") for call in values["calls"])
    assert sum(not call.error and call.tool == "search_web_jobs" for call in values["calls"]) <= MAX_WEB_CALLS
    assert values["result"].evidence[0].source == "Google Jobs"


def test_unused_web_search_is_added_after_a_thin_first_round():
    class Web:
        def search(self, query, place, token=None, now=None):
            return JobPage(query=query, postings=[posting(200 + i, source="Google Jobs") for i in range(20)],
                           boards_checked=["Google Jobs"])

    boards_only = [("search_company_boards", {"title": "Data analyst", "max_age_days": 30})]
    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": True, "rationale": "x"}},
                      tool_rounds=[boards_only, [("search_company_boards", {"title": "Data analyst",
                                                                             "max_age_days": 60})]])
    graph, _ = start(fake_deps(model, FakeBoards([]), Web()))
    values = resume(graph)
    web = [call for call in values["calls"] if call.tool == "search_web_jobs"]
    assert len(web) == 1 and web[0].round == 1 and web[0].chosen_by == "fallback"
    assert values["result"].matched == 20


def test_failed_sources_stop_the_run_and_a_retry_resumes_from_the_saved_point(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    boards = FakeBoards([posting(i) for i in range(20)], fail="HTTP 429")
    graph, _ = start(fake_deps(None, boards))
    with pytest.raises(JobsError) as exc:
        run_search(graph, CONFIG)
    assert exc.value.status_code == 429
    assert graph.get_state(CONFIG).next == ("tools",)
    boards.fail = None
    result = run_search(graph, CONFIG)
    assert result.matched == 20
    boards.postings = boards.postings[:16]
    rerun = run_search(graph, CONFIG, titles=["Data analyst"])
    assert rerun.matched == 16
    assert graph.get_state(CONFIG).values["plan"].drafted_by == "user"


def test_batches_run_in_parallel_and_merge_once_per_posting():
    snippets = "Python, Postgres and PostgreSQL. mail@example.test"
    boards = FakeBoards([posting(i, snippet=snippets) for i in range(60)])
    seen = []

    def skills(messages):
        import json
        batch = json.loads(messages[-1][1])
        seen.append(batch)
        return {"postings": [{"posting_id": item["posting_id"], "skills": ["Postgres", "PostgreSQL", "Python"]}
                             for item in batch]}

    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"},
                                  "SkillBatch": skills})
    graph, _ = start(fake_deps(model, boards))
    brief = resume(graph)["result"].brief
    assert len(seen) == 4 and max(map(len, seen)) == 12
    assert all("example.test" not in item["excerpt"] for batch in seen for item in batch)
    assert {item.label: item.count for item in brief.skills} == {"PostgreSQL": 48, "Python": 48}
    assert brief.skill_postings == 48 and brief.matched_postings == 60


def test_works_without_a_model_using_rules_and_fallback_calls():
    graph, state = start(fake_deps(None, FakeBoards([posting(i) for i in range(16)])))
    assert state["__interrupt__"][0].value["plan"]["drafted_by"] == "rules"
    values = resume(graph)
    assert all(call.chosen_by == "fallback" for call in values["calls"])
    assert values["result"].brief.written_by == "template"


def test_unsupported_location_asks_before_any_model_call():
    model = FakeModel()
    _, state = start(fake_deps(model), Request(role="Data analyst", location="Paris, France"))
    assert state["status"] == "clarify"
    assert "India or the United States" in state["questions"]["location"]


def test_typed_city_is_resolved_and_ambiguous_city_is_asked():
    _, state = start(fake_deps(None), Request(role="Data analyst", location="Bangalore"))
    assert state["request"].place_id == "1277333"
    _, state = start(fake_deps(None), Request(role="Data analyst", location="Austin"))
    assert state["status"] == "clarify" and set(state["questions"]) == {"location"}


def test_model_can_add_a_role_question_but_not_repeat_answered_fields():
    model = FakeModel(structured={"Clarity": [
        {"role_question": "Which kind of consultant?", "location_question": ""},
        {"role_question": "Which kind again?", "location_question": ""}],
        "PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"}})
    graph, state = start(fake_deps(model), Request(role="Strategy lead", location="Bengaluru"))
    assert state["questions"] == {"role": "Which kind of consultant?"}
    resumed = graph.invoke(Command(resume={"role": "Strategy consultant"}), CONFIG)
    assert resumed["status"] == "ready"


def test_groq_rate_limit_and_timeout_provide_safe_recovery_details():
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(429, request=request, headers={"Retry-After": "12"})
    limited = groq_failure(RateLimitError("private details", response=response, body=None))
    assert limited.status_code == 429 and limited.retry_after == 12
    assert "private details" not in str(limited)
    assert groq_failure(APITimeoutError(request=request)).status_code == 504


def test_run_needs_a_groq_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    graph, _ = start(fake_deps(None))
    with pytest.raises(JobsError, match="GROQ_API_KEY"):
        run_search(graph, CONFIG)
    assert NOW


def test_trace_records_rejections_broadening_and_clarification():
    recorder = MemoryRecorder()
    config = {"configurable": {"thread_id": "traced", "recorder": recorder}}
    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"}},
                      tool_rounds=[[("search_company_boards", {"title": "Data analyst", "max_age_days": 30}),
                                    ("search_company_boards", {"title": "Chef", "max_age_days": 30})]])
    graph = build_graph(deps=fake_deps(model, FakeBoards([posting(1, days=2)])))
    graph.invoke({"request": Request(role="Data analyst", location="Texas")}, config)
    graph.invoke(Command(resume={"location": "Austin, Texas, United States", "place_id": "4671654"}), config)
    graph.invoke(Command(resume={"approved": True, "titles": None}), config)
    kinds = [step["kind"] for step in recorder.steps]
    assert kinds[:5] == ["request.understood", "clarify.asked", "clarify.answered", "request.understood",
                         "plan.drafted"]
    assert recorder.steps[1]["status"] == "waiting" and recorder.steps[2]["actor"] == "user"
    assert recorder.steps[5]["kind"] == "plan.approved" and recorder.steps[5]["actor"] == "user"
    rejected = next(step for step in recorder.steps if step["kind"] == "tool.rejected")
    assert rejected["title"] == "Rejected company boards for 'Chef', 30 days: title not in the approved plan"
    assert kinds.count("broaden.chosen") == 2 and kinds.count("round.checked") == 3
    assert all(step["actor"] == "rule" for step in recorder.steps if step["kind"] == "broaden.chosen")
    assert kinds[-2:] == ["metrics.computed", "brief.written"]


class PagedWeb:
    def __init__(self):
        self.calls = 0

    def search(self, query, place, token=None, now=None):
        self.calls += 1
        postings = [posting(300 + self.calls * 10 + i, title=query.title, source="Google Jobs") for i in range(20)]
        return JobPage(query=query, postings=postings, boards_checked=["Google Jobs"], next_page="next")


def run_with_quota(used, tool_rounds, titles=("Business data analyst",)):
    recorder = MemoryRecorder(web_used=used)
    config = {"configurable": {"thread_id": f"quota-{used}", "recorder": recorder}}
    web = PagedWeb()
    model = FakeModel(structured={"PlanDraft": {"title_variants": list(titles), "use_web_search": True,
                                                "rationale": "x"}}, tool_rounds=tool_rounds)
    graph = build_graph(deps=fake_deps(model, FakeBoards([]), web))
    graph.invoke({"request": BENGALURU}, config)
    graph.invoke(Command(resume={"approved": True, "titles": None}), config)
    return recorder, web, graph.get_state(config).values


def test_monthly_web_limit_stops_web_calls_and_says_why():
    two_web = [("search_web_jobs", {"title": "Data analyst", "page": 1}),
               ("search_web_jobs", {"title": "Business data analyst", "page": 1})]
    recorder, web, values = run_with_quota(239, [two_web])
    assert web.calls == 1
    assert [call.error for call in values["calls"] if call.error] == ["Rejected: monthly web search limit reached."]
    assert any(step["title"].endswith("monthly web search limit reached") for step in recorder.steps)
    recorder, web, values = run_with_quota(240, [two_web])
    plan = next(step for step in recorder.steps if step["kind"] == "plan.drafted")
    assert web.calls == 0 and not values["plan"].web_search
    assert "web search off" in plan["title"] and "240 of 250 monthly searches are used" in plan["reason"]


def test_model_steps_carry_token_counts():
    recorder, _, _ = run_with_quota(0, [[("search_web_jobs", {"title": "Data analyst", "page": 1})]])
    tokens = {step["kind"]: (step.get("tokens_in", 0), step.get("tokens_out", 0)) for step in recorder.steps}
    assert tokens["plan.drafted"] == (100, 20) and tokens["tool.proposed"] == (200, 40)
    assert tokens["round.checked"] == (0, 0) and tokens["metrics.computed"] == (0, 0)
    assert recorder.web_searches_this_month() == 1


def test_search_tools_are_bound_and_hide_the_injected_scope():
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from scour.agent.graph import search_company_boards, search_web_jobs
    boards = convert_to_openai_tool(search_company_boards)["function"]["parameters"]["properties"]
    web = convert_to_openai_tool(search_web_jobs)["function"]["parameters"]["properties"]
    assert set(boards) == {"title", "max_age_days"} and set(web) == {"title", "page"}
    model = FakeModel(structured={"PlanDraft": {"title_variants": [], "use_web_search": False, "rationale": "x"}},
                      tool_rounds=[[("search_company_boards", {"title": "Data analyst", "max_age_days": 30})]])
    graph, _ = start(fake_deps(model, FakeBoards([posting(i) for i in range(20)])))
    resume(graph)
    assert model.bound == [["search_company_boards"]]
    asked = [messages for kind, messages in model.prompts if kind == "tools"]
    assert any(getattr(message, "type", "") == "tool" for message in asked[-1])


def test_one_tool_call_per_reply_still_fills_a_round_up_to_four():
    titles = {"title_variants": ["Business data analyst", "Reporting analyst"], "use_web_search": False,
              "rationale": "x"}
    round_ = [("search_company_boards", {"title": title, "max_age_days": days})
              for title in ("Data analyst", "Business data analyst", "Reporting analyst") for days in (30, 20)]
    model = FakeModel(structured={"PlanDraft": titles}, tool_rounds=[round_], one_call_per_reply=True)
    graph, _ = start(fake_deps(model, FakeBoards([posting(i) for i in range(20)])))
    values = resume(graph)
    first = [call for call in values["calls"] if call.round == 0 and not call.error]
    assert len(first) == 4 and all(call.chosen_by == "model" for call in first)
    assert model.tool_requests == 4


def test_calls_in_one_round_run_at_the_same_time():
    import threading
    import time as clock

    class SlowBoards(FakeBoards):
        def __init__(self, postings):
            super().__init__(postings)
            self.active = self.most = 0
            self.lock = threading.Lock()

        def collect(self, query, place=None):
            with self.lock:
                self.active += 1
                self.most = max(self.most, self.active)
            clock.sleep(0.2)
            with self.lock:
                self.active -= 1
            return super().collect(query, place)

    boards = SlowBoards([posting(i) for i in range(20)])
    titles = {"title_variants": ["Business data analyst", "Reporting analyst"], "use_web_search": False, "rationale": "x"}
    model = FakeModel(structured={"PlanDraft": titles}, tool_rounds=[[("search_company_boards", {"title": title, "max_age_days": 30})
                                                                      for title in ("Data analyst", "Business data analyst", "Reporting analyst")]])
    graph, _ = start(fake_deps(model, boards))
    values = resume(graph)
    assert boards.most > 1
    assert [call.title for call in values["calls"] if not call.error][:3] == ["Data analyst", "Business data analyst",
                                                                              "Reporting analyst"]


class DownBoards(FakeBoards):
    name = "Lever"

    def collect(self, query, place=None):
        return [], [], {"Palantir": "HTTP 503"}, []


def test_board_health_is_recorded_per_provider_and_keeps_the_last_good_check():
    recorder = MemoryRecorder()
    config = {"configurable": {"thread_id": "health", "recorder": recorder}}
    model = FakeModel(tool_rounds=[[("search_company_boards", {"title": "Data analyst", "max_age_days": 30})]])
    deps = fake_deps(model, FakeBoards([posting(1, days=2)]))
    deps.providers = lambda client: [FakeBoards([posting(1, days=2)]), DownBoards([])]
    graph = build_graph(deps=deps)
    graph.invoke({"request": Request(role="Data analyst", location="Bengaluru")}, config)
    graph.invoke(Command(resume={"approved": True, "titles": None}), config)
    assert recorder.source_status[("Fake", "Fake")]["last_ok"] and recorder.source_status[("Fake", "Fake")]["last_error"] is None
    assert recorder.source_status[("Lever", "Palantir")]["last_error"] == "HTTP 503"
    assert recorder.source_status[("Lever", "Palantir")]["last_ok"] is None
    good = recorder.source_status[("Fake", "Fake")]["last_ok"]
    recorder.sources([("Fake", "Fake", "timed out")])
    assert recorder.source_status[("Fake", "Fake")] == {**recorder.source_status[("Fake", "Fake")], "last_ok": good,
                                                         "last_error": "timed out"}
