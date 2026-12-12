from datetime import datetime, timedelta, timezone
import json

import httpx
import pytest
from langchain_groq import ChatGroq

import jobs
from jobs import Ashby, Greenhouse, JobQuery, JobsError, search_boards
from provider_probe import probe_groq


def query():
    return JobQuery(country="us", title="Software engineer", location="Austin, TX",
                    max_age_days=30, page=1, page_size=10)


def listing(**changes):
    return {
        "title": "Senior Software Engineer",
        "location": "Austin, TX",
        "address": {"postalAddress": {"addressCountry": "USA"}},
        "publishedAt": datetime.now(timezone.utc).isoformat(),
        "jobUrl": "https://jobs.ashbyhq.com/test/123",
        "descriptionPlain": "Python and SQL",
        "compensation": {"summaryComponents": [{
            "compensationType": "Salary", "currencyCode": "USD", "interval": "1 YEAR",
            "minValue": 100000, "maxValue": 130000,
        }]},
        **changes,
    }


def test_ashby_matches_area_and_reports_coverage(monkeypatch):
    monkeypatch.setattr(jobs, "EMPLOYERS", {"sample": "Sample", "limited": "Limited"})

    def handle(request):
        assert request.url.host == "api.ashbyhq.com"
        assert request.url.params["includeCompensation"] == "true"
        if request.url.path.endswith("/limited"):
            return httpx.Response(429, text="Untrusted body")
        return httpx.Response(200, json={"jobs": [
            listing(), listing(jobUrl="https://jobs.ashbyhq.com/test/123?duplicate=1"),
            listing(location="Remote, USA"),
            listing(isListed=False),
            listing(location="Austin, TX", address={"postalAddress": {"addressCountry": "India"}}),
            listing(jobUrl="https://example.test/job"),
            listing(jobUrl="https://jobs.ashbyhq.com/test/456", location="Chicago",
                    secondaryLocations=[{"location": "Austin, Texas"}], compensation=None),
        ]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        page = Ashby(client).search(query())
    assert page.provider_count == 2
    assert page.skipped == 1
    assert page.boards_checked == ["Sample"]
    assert page.board_errors == {"Limited": "HTTP 429"}
    assert next(posting for posting in page.postings if posting.id.endswith("123")).pay.currency == "USD"
    secondary = next(posting for posting in page.postings if posting.id.endswith("456"))
    assert secondary.pay is None
    assert secondary.location == "Austin, Texas"


def test_ashby_timeout(monkeypatch):
    monkeypatch.setattr(jobs, "EMPLOYERS", {"sample": "Sample"})

    def handle(request):
        raise httpx.ReadTimeout("private details", request=request)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(JobsError, match="All configured employer boards failed"):
            Ashby(client).search(query())


def test_all_boards_rate_limited(monkeypatch):
    monkeypatch.setattr(jobs, "EMPLOYERS", {"sample": "Sample"})
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(429))) as client:
        with pytest.raises(JobsError) as exc:
            Ashby(client).search(query())
    assert exc.value.status_code == 429


def test_combined_search_fetches_details_only_for_matching_records(monkeypatch):
    monkeypatch.setattr(jobs, "EMPLOYERS", {"sample": "Sample"})
    monkeypatch.setattr(jobs, "GREENHOUSE_EMPLOYERS", {"company": "Company"})
    record = {
        "id": 12, "title": "Software Engineer", "location": {"name": "Austin, Texas"},
        "first_published": datetime.now(timezone.utc).isoformat(),
        "absolute_url": "https://boards.greenhouse.io/company/jobs/12",
        "content": "&lt;p&gt;Python&lt;/p&gt;",
    }
    details = []

    def handle(request):
        if request.url.host == "api.ashbyhq.com":
            return httpx.Response(200, json={"jobs": [listing()]})
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": [
                record, record, {**record, "id": 98, "location": {"name": "New York"}},
                {**record, "id": 44, "absolute_url": "https://boards.greenhouse.io/company/jobs/44",
                 "first_published": (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()},
            ]})
        details.append(request.url.path)
        assert request.url.params["pay_transparency"] == "true"
        return httpx.Response(200, json={"pay_input_ranges": [{
            "title": "Annual base salary", "currency_type": "USD",
            "min_cents": 12000000, "max_cents": 16000000,
        }]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        page = search_boards(query(), [Ashby(client), Greenhouse(client)])
        broader = search_boards(query(), [Ashby(client), Greenhouse(client)], enrich=False,
                                broaden_below=20)
    assert page.provider_count == 2
    assert page.boards_checked == ["Sample", "Company"]
    assert details == ["/v1/boards/company/jobs/12"]
    result = next(posting for posting in page.postings if posting.source == "Greenhouse")
    assert result.snippet == "Python"
    assert result.pay.interval == "1 YEAR"
    assert result.pay.minimum == 120000
    assert broader.initial_matches == 2
    assert broader.provider_count == 3
    assert broader.query.max_age_days == 60


def test_groq_probe_uses_separate_calls():
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        message = {"role": "assistant"}
        if len(requests) == 1:
            assert body["tools"][0]["function"]["name"] == "search_jobs"
            assert "response_format" not in body
            message.update(content=None, tool_calls=[{
                "id": "call_one", "type": "function",
                "function": {"name": "search_jobs", "arguments": query().model_dump_json()},
            }])
        else:
            assert "tools" not in body
            assert body["response_format"]["json_schema"]["strict"] is True
            assert body["response_format"]["json_schema"]["schema"]["additionalProperties"] is False
            message["content"] = '{"outcome":"ok","posting_count":0}'
        return httpx.Response(200, json={
            "id": "fake-response", "created": 0, "model": body["model"], "object": "chat.completion",
            "choices": [{"index": 0, "message": message,
                         "finish_reason": "tool_calls" if len(requests) == 1 else "stop"}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 25, "total_tokens": 75},
        })

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        model = ChatGroq(model="openai/gpt-oss-120b", api_key="mock-key", http_client=client)
        report = probe_groq(model)
    assert len(requests) == 2
    assert report["schema_result"]["posting_count"] == 0
    assert report["usage"]["schema"]["total_tokens"] == 75
