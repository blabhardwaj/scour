from types import SimpleNamespace

from groq import APITimeoutError, RateLimitError
import httpx
import pytest

from intake import Request
from jobs import JobPage, JobQuery, JobsError
from research import build_research_graph, groq_failure, run_research


SCOPE = Request(role="Software engineer", location="Austin, Texas, United States", place_id="4671654")


def plan_response(**updates):
    args = {
        "title": SCOPE.role, "location": SCOPE.location, "country": "us",
        "max_age_days": 30, "page": 1, "page_size": 30,
    }
    args.update(updates)
    return SimpleNamespace(tool_calls=[{"name": "search_jobs", "args": args}])


class Planner:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.attempts = 0

    def bind_tools(self, tools, tool_choice):
        assert tool_choice == tools[0].name
        return self

    def invoke(self, messages):
        self.attempts += 1
        result = next(self.responses)
        if isinstance(result, Exception):
            raise result
        return result


def test_invalid_plan_retries_once_before_any_board_call():
    model = Planner(plan_response(location="Wrong city"), plan_response(country="in"))
    calls = []

    def search(query: JobQuery):
        calls.append(query)
        return JobPage(query=query, provider_count=0, postings=[], skipped=0, boards_checked=["Test"])

    result = build_research_graph(model, search).invoke({"request": SCOPE})["result"]
    assert model.attempts == 2
    assert len(calls) == 1 and calls[0].country == "us"
    assert result.brief.hiring_outlook == "Insufficient evidence"


def test_malformed_plan_exhausts_budget_without_retrieval():
    model = Planner(plan_response(page=2), SimpleNamespace(tool_calls=[]))

    def search(query):
        pytest.fail("Board search ran without a valid plan.")

    with pytest.raises(JobsError) as exc:
        build_research_graph(model, search).invoke({"request": SCOPE})
    assert exc.value.status_code == 502 and model.attempts == 2


def test_unsupported_scope_never_reaches_the_model(monkeypatch):
    monkeypatch.setattr("research.ChatGroq", lambda **kwargs: pytest.fail("Called Groq for invalid scope."))
    with pytest.raises(JobsError) as exc:
        run_research(Request(role="Engineer", location="Paris, France"))
    assert exc.value.status_code == 422


def test_groq_rate_limit_and_timeout_provide_safe_recovery_details():
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(429, request=request, headers={"Retry-After": "12"})
    limited = groq_failure(RateLimitError("private details", response=response, body=None))
    assert limited.status_code == 429 and limited.retry_after == 12
    assert "private details" not in str(limited)
    timed_out = groq_failure(APITimeoutError(request=request))
    assert timed_out.status_code == 504
