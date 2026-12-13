from datetime import datetime, timedelta, timezone
import json

import httpx
import pytest
from langchain_groq import ChatGroq

from scour import sources as jobs
from scour.sources import ashby, greenhouse, lever
from scour.sources import Ashby, GoogleJobs, Greenhouse, JobQuery, JobsError, Lever, pay_from_text, posted_date, search_boards
from scour.places import PLACES
from scour.probe import probe_groq


def query():
    return JobQuery(country="us", title="Software engineer", location="Austin, TX", max_age_days=30)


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
    monkeypatch.setattr(ashby, "EMPLOYERS", {"sample": "Sample", "limited": "Limited"})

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
        page = search_boards(query(), [Ashby(client)])
    assert len(page.postings) == 2
    assert page.skipped == 1
    assert page.boards_checked == ["Sample"]
    assert page.board_errors == {"Limited": "HTTP 429"}
    assert next(posting for posting in page.postings if posting.id.endswith("123")).pay.currency == "USD"
    secondary = next(posting for posting in page.postings if posting.id.endswith("456"))
    assert secondary.pay is None
    assert secondary.location == "Austin, Texas"


def test_ashby_timeout(monkeypatch):
    monkeypatch.setattr(ashby, "EMPLOYERS", {"sample": "Sample"})

    def handle(request):
        raise httpx.ReadTimeout("private details", request=request)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(JobsError, match="All configured employer boards failed"):
            search_boards(query(), [Ashby(client)])


def test_all_boards_rate_limited(monkeypatch):
    monkeypatch.setattr(ashby, "EMPLOYERS", {"sample": "Sample"})
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(429))) as client:
        with pytest.raises(JobsError) as exc:
            search_boards(query(), [Ashby(client)])
    assert exc.value.status_code == 429


def test_combined_search_fetches_details_only_for_matching_records(monkeypatch):
    monkeypatch.setattr(ashby, "EMPLOYERS", {"sample": "Sample"})
    monkeypatch.setattr(greenhouse, "GREENHOUSE_EMPLOYERS", {"company": "Company"})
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
        jobs.clear_cache()
        broader = search_boards(query().model_copy(update={"max_age_days": 60}),
                                [Ashby(client), Greenhouse(client)], enrich=False)
    assert len(page.postings) == 2
    assert page.boards_checked == ["Sample", "Company"]
    assert details == ["/v1/boards/company/jobs/12"]
    result = next(posting for posting in page.postings if posting.source == "Greenhouse")
    assert result.snippet == "Python"
    assert result.pay.interval == "1 YEAR"
    assert result.pay.minimum == 120000
    assert len(broader.postings) == 3


def test_groq_probe_uses_separate_calls():
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        message = {"role": "assistant"}
        if len(requests) == 1:
            assert body["tools"][0]["function"]["name"] == "search_company_boards"
            assert body["tool_choice"] == "required"
            assert set(body["tools"][0]["function"]["parameters"]["properties"]) == {"title", "max_age_days"}
            assert "response_format" not in body
            message.update(content=None, tool_calls=[{
                "id": "call_one", "type": "function",
                "function": {"name": "search_company_boards",
                             "arguments": json.dumps({"title": "Data analyst", "max_age_days": 30})},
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


def lever_item(**changes):
    return {
        "id": "abc", "text": "Senior Software Engineer", "country": "US",
        "categories": {"location": "Austin, TX", "allLocations": ["Austin, TX"]},
        "createdAt": int(datetime.now(timezone.utc).timestamp() * 1000),
        "hostedUrl": "https://jobs.lever.co/sample/abc", "descriptionPlain": "Go and Kubernetes",
        "salaryRange": {"min": 150000, "max": 190000, "currency": "USD", "interval": "per-year-salary"},
        **changes,
    }


def test_lever_parses_pay_location_and_age(monkeypatch):
    monkeypatch.setattr(lever, "LEVER_EMPLOYERS", {"sample": "Sample"})
    old = int((datetime.now(timezone.utc) - timedelta(days=90)).timestamp() * 1000)

    def handle(request):
        assert request.url.host == "api.lever.co" and request.url.params["mode"] == "json"
        return httpx.Response(200, json=[
            lever_item(), lever_item(id="old", hostedUrl="https://jobs.lever.co/sample/old", createdAt=old),
            lever_item(id="far", hostedUrl="https://jobs.lever.co/sample/far", country="IN",
                       categories={"location": "Austin, TX"}),
            lever_item(id="bad", hostedUrl="https://evil.test/x"),
        ])

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        page = search_boards(query(), [Lever(client)], place=PLACES["4671654"])
    assert [p.id for p in page.postings] == ["lever:sample:abc"]
    assert page.postings[0].pay.minimum == 150000 and page.postings[0].pay.interval == "1 YEAR"
    assert page.skipped == 1


def test_board_responses_are_cached_between_calls(monkeypatch):
    monkeypatch.setattr(ashby, "EMPLOYERS", {"sample": "Sample"})
    hits = []

    def handle(request):
        hits.append(request.url.path)
        return httpx.Response(200, json={"jobs": [listing()]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        search_boards(query(), [Ashby(client)])
        search_boards(query().model_copy(update={"title": "Engineer", "max_age_days": 60}), [Ashby(client)])
    assert len(hits) == 1


@pytest.mark.parametrize("text, country, expected", [
    ("$80K–$120K a year", "us", ("USD", "1 YEAR", 80_000, 120_000)),
    ("$45–$55 an hour", "us", ("USD", "1 HOUR", 45, 55)),
    ("₹6–9 lakhs a year", "in", ("INR", "1 YEAR", 600_000, 900_000)),
    ("₹30K–50K a month", "in", ("INR", "1 MONTH", 30_000, 50_000)),
    ("$90,000 a year", "us", ("USD", "1 YEAR", 90_000, 90_000)),
    ("145K–175K a year", "us", ("USD", "1 YEAR", 145_000, 175_000)),
    ("6,666.66–7,083.33 a month", "us", ("USD", "1 MONTH", 6_666.66, 7_083.33)),
    ("4–6 lakhs a year", "in", ("INR", "1 YEAR", 400_000, 600_000)),
])
def test_salary_text_parsing(text, country, expected):
    pay = pay_from_text(text, country)
    assert (pay.currency, pay.interval, pay.minimum, pay.maximum) == expected


@pytest.mark.parametrize("text, country", [
    ("Competitive", "us"), ("$80K–$120K", "us"), ("₹6–9 lakhs a year", "us"), ("$12 a year", "us"), (None, "us"),
    ("€50K–60K a year", "us"),
])
def test_salary_text_without_unit_currency_or_market_is_ignored(text, country):
    assert pay_from_text(text, country) is None


def test_relative_dates():
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)
    assert posted_date("3 days ago", now) == now - timedelta(days=3)
    assert posted_date("an hour ago", now) == now - timedelta(hours=1)
    assert posted_date("30+ days ago", now) == now - timedelta(days=30)
    assert posted_date("Full-time", now) is None


def google_item(**changes):
    return {
        "title": "Software Engineer II", "company_name": "Acme", "location": "Austin, TX", "via": "via LinkedIn",
        "description": "Python services", "job_id": "eyJqb2IiOjF9",
        "detected_extensions": {"posted_at": "2 days ago", "salary": "$120K–$150K a year"},
        "apply_options": [{"title": "LinkedIn", "link": "https://www.linkedin.com/jobs/view/1"}],
        **changes,
    }


def test_google_jobs_parses_listings_from_job_sites():
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)

    def handle(request):
        assert request.url.host == "serpapi.com"
        assert request.url.params["engine"] == "google_jobs" and request.url.params["gl"] == "us"
        assert request.url.params["q"] == "Software engineer Austin"
        return httpx.Response(200, json={"jobs_results": [
            google_item(), google_item(job_id="x2", location="Austin, MN"),
            google_item(job_id="x3", detected_extensions={"posted_at": "2 months ago"}),
            google_item(job_id="x4", detected_extensions={}),
            google_item(job_id="x6", location="Anywhere"),
            google_item(job_id="x5", title="Sales Manager"),
        ], "serpapi_pagination": {"next_page_token": "token-2"}})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        page = GoogleJobs(client, "key").search(query(), PLACES["4671654"], now=now)
    assert len(page.postings) == 2 and page.skipped == 0 and page.next_page == "token-2"
    undated = next(p for p in page.postings if p.undated)
    assert undated.created == now and not undated.date_estimated
    found = next(p for p in page.postings if not p.undated)
    assert found.via == "LinkedIn" and found.date_estimated and found.created == now - timedelta(days=2)
    assert found.url == "https://www.linkedin.com/jobs/view/1"
    assert found.pay.minimum == 120_000 and found.source == "Google Jobs"


@pytest.mark.parametrize("status, body, code", [
    (200, {"error": "Google hasn't returned any results for this query."}, None),
    (401, {"error": "Invalid API key."}, 503),
    (429, {"error": "Your account has run out of searches."}, 429),
    (200, {"error": "Something else"}, 502),
])
def test_google_jobs_errors(status, body, code):
    def handle(request):
        return httpx.Response(status, json=body)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        service = GoogleJobs(client, "key")
        if code is None:
            assert service.search(query(), PLACES["4671654"]).postings == []
        else:
            with pytest.raises(JobsError) as exc:
                service.search(query(), PLACES["4671654"])
            assert exc.value.status_code == code
            assert "key" not in str(exc.value).casefold() or code == 503
