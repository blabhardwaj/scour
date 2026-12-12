from datetime import datetime, timezone
import json
from types import SimpleNamespace

from groq import RateLimitError
import httpx
from jobs import JobPage, JobPosting, JobQuery, PayRange
from market_brief import Mentions, SkillBatch, build_brief, markdown


NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


def listing(index, pay=None, snippet="Python and Postgres. PostgreSQL experience."):
    return JobPosting(id=str(index), title="Data analyst", location="Austin, TX",
                      company="Example", snippet=snippet, created=NOW,
                      url=f"https://jobs.ashbyhq.com/test/{index}", pay=pay)


def page(postings, **updates):
    query = JobQuery(country="us", title="Data analyst", location="Austin, TX",
                     max_age_days=30, page=1, page_size=30)
    return JobPage(query=query, provider_count=len(postings), postings=postings,
                   skipped=0, boards_checked=["Example"], **updates)


def test_pay_band_uses_one_currency_and_period():
    pay = [PayRange(currency="USD", interval="1 YEAR", minimum=value, maximum=value + 20_000)
           for value in (70_000, 80_000, 90_000, 100_000, 110_000)]
    pay.extend([
        PayRange(currency="INR", interval="1 YEAR", minimum=1_000_000, maximum=2_000_000),
        PayRange(currency="USD", interval="1 HOUR", minimum=70, maximum=100),
        PayRange(currency="USD", interval="UNSPECIFIED", minimum=70_000, maximum=90_000),
    ])
    source = page([listing(i, item) for i, item in enumerate(pay, 1)])
    brief = build_brief(source, now=NOW)
    assert brief.pay_reported == 8
    assert brief.pay_band.count == 5
    assert (brief.pay_band.lower, brief.pay_band.median, brief.pay_band.upper) == (90_000, 100_000, 110_000)
    assert brief.pay_band.evidence == [1, 2, 3, 4, 5]
    assert brief.hiring_outlook == "Insufficient evidence"
    evidence = [SimpleNamespace(title=j.title, employer=j.company, location=j.location, source=j.source,
                                published=j.created, url=j.url) for j in source.postings]
    export = markdown(brief, evidence)
    assert "90,000.00–110,000.00 per year" in export
    assert "[5](#posting-5)" in export
    assert 'id="posting-5"' in export


def test_empty_and_sparse_samples_have_no_salary_band():
    empty = build_brief(page([]), now=NOW)
    assert empty.pay_band is None
    assert empty.recommended_title is None
    assert empty.hiring_outlook == "Insufficient evidence"
    pay = PayRange(currency="USD", interval="1 YEAR", minimum=50_000, maximum=60_000)
    partial = build_brief(page([listing(1, pay)], board_errors={"Unavailable": "HTTP 429"}), now=NOW)
    assert partial.pay_band is None
    assert partial.outlook_confidence == "Low"
    assert any("Unavailable" in note for note in partial.notes)


class FakeExtractor:
    def __init__(self):
        self.batches = []

    def with_structured_output(self, schema, **config):
        assert schema is SkillBatch
        assert config == {"method": "json_schema", "strict": True}
        return self

    def invoke(self, messages):
        batch = json.loads(messages[-1][1])
        self.batches.append(batch)
        return SkillBatch(postings=[
            Mentions(posting_id=item["posting_id"], skills=["Postgres", "PostgreSQL", "Python", "Unseen"])
            for item in batch
        ])


def test_skills_batch_merge_grounding_and_redaction():
    model = FakeExtractor()
    source = page([listing(i, snippet="Python, Postgres and PostgreSQL. mail@example.test 123-555-1234 "
                           "https://example.test/long") for i in range(201)])
    brief = build_brief(source, model, NOW)
    assert max(map(len, model.batches)) == 6
    assert len(model.batches) == 34
    assert all("example.test" not in item["excerpt"] and "123-555-1234" not in item["excerpt"]
               for batch in model.batches for item in batch)
    assert {item.label: item.count for item in brief.skills} == {"PostgreSQL": 201, "Python": 201}
    assert all(item.evidence == list(range(1, 202)) for item in brief.skills)
    assert brief.fallback_batches == 0


def test_invalid_model_batch_uses_local_skills():
    class BrokenExtractor(FakeExtractor):
        def invoke(self, messages):
            return SkillBatch(postings=[Mentions(posting_id=99, skills=["Python"])])

    brief = build_brief(page([listing(1)]), BrokenExtractor(), NOW)
    assert brief.fallback_batches == 1
    assert {item.label for item in brief.skills} == {"Python", "PostgreSQL"}
    assert all(item.confidence == "Low" for item in brief.skills)


def test_groq_outage_falls_back_for_remaining_batches_without_more_calls():
    class Unavailable(FakeExtractor):
        def invoke(self, messages):
            self.batches.append(messages)
            response = httpx.Response(429, request=httpx.Request("POST", "https://api.groq.com/"))
            raise RateLimitError("rate limited", response=response, body=None)

    model = Unavailable()
    brief = build_brief(page([listing(i) for i in range(13)]), model, NOW)
    assert len(model.batches) == 1
    assert brief.fallback_batches == 3
    assert all(item.count == 13 for item in brief.skills)
