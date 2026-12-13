from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from groq import RateLimitError
import httpx

from scour.sources import JobPosting, PayRange
from scour.analysis.brief import BriefText, Mentions, RunFacts, SkillBatch, build_brief, extract_batch, markdown

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


def listing(index, pay=None, snippet="Python and Postgres. PostgreSQL experience.", company="Example", days=0):
    return JobPosting(id=str(index), title="Data analyst", location="Austin, TX", company=company,
                      snippet=snippet, created=NOW - timedelta(days=days),
                      url=f"https://jobs.ashbyhq.com/test/{index}", pay=pay)


def facts(**changes):
    return RunFacts(**{"role": "Data analyst", "location": "Austin, Texas, United States", "country": "us",
                       "window_days": 30, "sources": ["Example"], **changes})


def test_pay_band_uses_one_currency_and_period():
    pay = [PayRange(currency="USD", interval="1 YEAR", minimum=value, maximum=value + 20_000)
           for value in (70_000, 80_000, 90_000, 100_000, 110_000)]
    pay.extend([
        PayRange(currency="INR", interval="1 YEAR", minimum=1_000_000, maximum=2_000_000),
        PayRange(currency="USD", interval="1 HOUR", minimum=70, maximum=100),
        PayRange(currency="USD", interval="UNSPECIFIED", minimum=70_000, maximum=90_000),
    ])
    postings = [listing(i, item) for i, item in enumerate(pay, 1)]
    brief = build_brief(postings, facts(), {}, [], now=NOW)
    assert brief.pay_reported == 8
    assert brief.pay_band.count == 5
    assert (brief.pay_band.lower, brief.pay_band.median, brief.pay_band.upper) == (90_000, 100_000, 110_000)
    assert brief.pay_band.evidence == [1, 2, 3, 4, 5]
    assert brief.hiring_outlook == "Favourable" and brief.outlook_confidence == "Low"
    assert brief.recommended_pay.startswith("USD 90,000–110,000 per year")
    evidence = [SimpleNamespace(title=j.title, employer=j.company, location=j.location, source=j.source, via=None,
                                published=j.created, date_estimated=False, undated=False, url=j.url) for j in postings]
    export = markdown(brief, evidence)
    assert "90,000–110,000 per year (median 100,000" in export
    assert "[5](#posting-5)" in export and 'id="posting-5"' in export


def test_outlook_is_always_one_of_three_values():
    many = [listing(i, company=f"Employer {i % 12}") for i in range(30)]
    assert build_brief(many, facts(), {}, [], now=NOW).hiring_outlook == "Hard to fill"
    older = [listing(i, company=f"Employer {i % 12}", days=20) for i in range(30)]
    competitive = build_brief(older, facts(), {}, [], now=NOW)
    assert competitive.hiring_outlook == "Competitive" and competitive.outlook_confidence == "Medium"
    empty = build_brief([], facts(), {}, [], now=NOW)
    assert empty.hiring_outlook == "Favourable" and empty.outlook_confidence == "Low"
    assert empty.pay_band is None and empty.recommended_title is None


def test_source_failures_lower_confidence_and_are_noted():
    pay = PayRange(currency="USD", interval="1 YEAR", minimum=50_000, maximum=60_000)
    partial = build_brief([listing(1, pay)], facts(source_errors={"Google Jobs": "HTTP 429"}), {}, [], now=NOW)
    assert partial.pay_band is None
    assert partial.outlook_confidence == "Low"
    assert any("Google Jobs (HTTP 429)" in note for note in partial.notes)


class FakeExtractor:
    def __init__(self):
        self.batches = []

    def with_structured_output(self, schema, **config):
        assert config == {"method": "json_schema", "strict": True, "include_raw": True}
        self.schema = schema
        return self

    def invoke(self, messages):
        return {"raw": None, "parsed": self.answer(messages), "parsing_error": None}

    def answer(self, messages):
        import json
        batch = json.loads(messages[-1][1])
        self.batches.append(batch)
        return SkillBatch(postings=[
            Mentions(posting_id=item["posting_id"], skills=["Postgres", "PostgreSQL", "Python", "Unseen"])
            for item in batch
        ])


def test_batch_extraction_grounds_and_merges_variants():
    result = extract_batch({1: "Python, Postgres and PostgreSQL.", 2: "Python only."}, FakeExtractor())
    assert result.mentions == {1: ["PostgreSQL", "Python"], 2: ["Python"]}
    assert not result.fallback


def test_invalid_batch_uses_local_skills_and_outage_is_reported():
    class Broken(FakeExtractor):
        def answer(self, messages):
            return SkillBatch(postings=[Mentions(posting_id=99, skills=["Python"])])

    assert extract_batch({1: "Python and Postgres"}, Broken()).fallback

    class Unavailable(FakeExtractor):
        def answer(self, messages):
            response = httpx.Response(429, request=httpx.Request("POST", "https://api.groq.com/"))
            raise RateLimitError("rate limited", response=response, body=None)

    outages = []
    result = extract_batch({1: "Python and Postgres"}, Unavailable(), lambda: outages.append(1))
    assert result.fallback and outages == [1]
    assert result.mentions == {1: ["PostgreSQL", "Python"]}


class Writer:
    def __init__(self, summary, reason="Many employers are hiring."):
        self.text = BriefText(summary=summary, outlook_reason=reason)
        self.prompts = []

    def with_structured_output(self, schema, **config):
        return self

    def invoke(self, messages):
        self.prompts.append(messages)
        return {"raw": None, "parsed": self.text, "parsing_error": None}


def test_model_summary_is_kept_only_when_every_number_is_grounded():
    postings = [listing(i, company=f"Employer {i % 4}") for i in range(12)]
    good = Writer("Twelve [[demand.ads]] ads is a small sample. We found 12 [[demand.ads]] ads from 4 "
                  "[[demand.employers]] employers. Pay was not disclosed.", "[[outlook]] Few employers are hiring.")
    brief = build_brief(postings, facts(), {}, [], good, NOW)
    assert brief.written_by == "model" and brief.summary == good.text.summary
    assert brief.cited == ["demand.ads", "demand.employers", "outlook"]
    assert brief.outlook_reason == "Few employers are hiring."
    invented = Writer("We found 12 [[demand.ads]] ads. Salaries average 95,000 dollars. Demand grew 40% this year.")
    brief = build_brief(postings, facts(), {}, [], invented, NOW)
    assert brief.written_by == "template" and brief.fallback_reason.startswith("numbers not in the cited claims: 40, 95000: We found 12 ads.")
    assert brief.summary.startswith("We found 12 [[demand.ads]] matching Data analyst ads from 4 employers")
    uncited = Writer("We found 12 ads from 4 employers. Pay was not disclosed.")
    assert build_brief(postings, facts(), {}, [], uncited, NOW).written_by == "template"
    wrong_claim = Writer("We found 12 [[demand.employers]] ads. Pay was not disclosed.")
    assert build_brief(postings, facts(), {}, [], wrong_claim, NOW).written_by == "template"
    unknown_key = Writer("We found 12 [[demand.jobs]] ads. Pay was not disclosed.")
    assert build_brief(postings, facts(), {}, [], unknown_key, NOW).fallback_reason.startswith("unknown claim key demand.jobs:")
    word = Writer("We found 12 [[demand.ads]] ads from 4 [[demand.employers]] employers. Only one skill was found.")
    assert build_brief(postings, facts(), {}, [], word, NOW).written_by == "template"
    one_sentence = Writer("We found 12 [[demand.ads]] ads.")
    assert build_brief(postings, facts(), {}, [], one_sentence, NOW).written_by == "template"


def test_number_check_accepts_rounded_band_edges_and_the_window():
    pay = [PayRange(currency="USD", interval="1 YEAR", minimum=value, maximum=value + 1)
           for value in (100_000, 110_000, 120_000, 130_000, 140_000)]
    postings = [listing(i, pay[i] if i < 5 else None, company=f"Employer {i % 4}") for i in range(12)]
    upper = build_brief(postings, facts(), {}, [], now=NOW).pay_band.upper
    assert upper != int(upper)
    text = (f"We found 12 [[demand.ads]] ads in 30 days. The band tops out at {int(upper):,} [[pay.band]]. "
            "Most ads are recent. Pay is often listed.")
    brief = build_brief(postings, facts(), {}, [], Writer(text, "[[outlook]] Few employers."), NOW)
    assert brief.written_by == "model", brief.fallback_reason
    five = Writer("One. Two. Three. Four. Five.")
    assert build_brief(postings, facts(), {}, [], five, NOW).fallback_reason.startswith("summary had 5 sentences")


def test_model_sees_pay_in_whole_units():
    pay = [PayRange(currency="USD", interval="1 YEAR", minimum=value, maximum=value + 1)
           for value in (100_000, 110_000, 120_000, 130_000, 140_000, 150_000)]
    postings = [listing(i, pay[i] if i < 6 else None, company=f"Employer {i % 4}") for i in range(12)]
    writer = Writer("We found 12 [[demand.ads]] ads. Pay was listed.")
    brief = build_brief(postings, facts(), {}, [], writer, NOW)
    assert brief.pay_band.median != int(brief.pay_band.median)
    prompt = str(writer.prompts[-1])
    assert str(brief.pay_band.median) not in prompt and f"{round(brief.pay_band.median)}" in prompt
