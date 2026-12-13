from types import SimpleNamespace

from scour.analysis.brief import BatchResult, build_brief, grounded, markdown, plain_text
from scour.analysis.claims import numbers_of
from scour.sources import PayRange
from test_market_brief import NOW, facts, listing
from test_runs import offline_client, wait_for

SKIPPED = {"evidence", "claims", "claim_keys", "clarifications", "clarification_questions"}


def numeric_leaves(value, path=""):
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in SKIPPED:
                yield from numeric_leaves(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from numeric_leaves(item, f"{path}.{i}")


def sample_brief():
    pay = [PayRange(currency="USD", interval="1 YEAR", minimum=value, maximum=value + 20_000)
           for value in (70_000, 80_000, 90_000, 100_000, 110_000)]
    postings = [listing(i, pay[i] if i < 5 else None, company=f"Employer {i % 4}", days=i) for i in range(12)]
    batches = {0: BatchResult(mentions={i: ["Python", "SQL"] if i % 2 else ["Python"] for i in range(1, 9)},
                              fallback=False)}
    return postings, build_brief(postings, facts(), batches, list(range(1, 9)), now=NOW,
                                 ids=[f"ad-{i}" for i in range(12)])


def test_every_number_in_the_brief_maps_to_a_claim():
    postings, brief = sample_brief()
    claims = {claim.key: claim for claim in brief.claims}
    leaves = list(numeric_leaves(brief.model_dump(mode="json")))
    assert len(leaves) > 15
    for path, number in leaves:
        assert path in brief.claim_keys, path
        assert float(number) in numbers_of(claims[brief.claim_keys[path]]), path
    assert claims[brief.claim_keys["hiring_outlook"]].value == brief.hiring_outlook
    assert claims["title.recommended"].value == brief.recommended_title
    required = {"demand.ads", "demand.employers", "demand.recent_7d", "title.recommended", "pay.disclosed_share",
                "pay.band", "outlook"}
    assert required <= set(claims)
    assert [key for key in claims if key.startswith("skill.")] == ["skill.python", "skill.sql"]
    assert claims["skill.sql"].numerator == 4 and claims["skill.sql"].denominator == 8
    assert claims["skill.sql"].posting_ids == ["ad-0", "ad-2", "ad-4", "ad-6"]
    assert claims["pay.band"].posting_ids == [f"ad-{i}" for i in range(5)]
    assert brief.analysed_postings == 8 and brief.matched_postings == 12
    assert all(claim.formula and claim.confidence_reason for claim in claims.values())


def test_markdown_still_renders_from_a_claim_brief():
    postings, brief = sample_brief()
    evidence = [SimpleNamespace(title=j.title, employer=j.company, location=j.location, source=j.source, via=None,
                                published=j.created, date_estimated=False, undated=False, url=j.url) for j in postings]
    export = markdown(brief, evidence)
    assert "12 matching postings from 4 employers" in export and "Python · 8/8" in export
    assert "## Pay" in export and "per year" in export


def test_runs_store_claims_that_point_at_kept_ads(tmp_path, monkeypatch):
    with offline_client(tmp_path, monkeypatch) as client:
        client.post("/api/v1/auth/register", json={"name": "A", "email": "a@example.test",
                                                   "password": "offline password"})
        created = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()
        run = wait_for(client, created["run"]["id"])
        claims = run["claims"]
        assert {"demand.ads", "outlook", "skills.analysed"} <= set(claims)
        assert claims["demand.ads"]["value"] == run["brief"]["brief"]["matched_postings"]
        assert "claims" not in run["brief"]["brief"] and run["brief"]["brief"]["claim_keys"]
        kept = client.get(f"/api/v1/runs/{run['id']}/postings?fate=kept&limit=200").json()["items"]
        assert {item["id"] for item in kept} >= set(claims["demand.ads"]["posting_ids"]) and kept
        exported = client.get(f"/api/v1/runs/{run['id']}/brief.json").json()
        assert exported["schema_version"] == 1 and exported["claims"] == claims


def test_three_disclosed_figures_are_listed_as_values_not_a_band():
    pay = [PayRange(currency="USD", interval="1 YEAR", minimum=value, maximum=value + 10_000)
           for value in (70_000, 85_000)] + [PayRange(currency="USD", interval="1 HOUR", minimum=40, maximum=40)]
    postings = [listing(i, pay[i] if i < 3 else None, company=f"Employer {i}") for i in range(8)]
    brief = build_brief(postings, facts(), {}, [], now=NOW, ids=[f"ad-{i}" for i in range(8)])
    claims = {claim.key: claim for claim in brief.claims}
    assert brief.pay_band is None and "pay.band" not in claims
    assert [(item.minimum, item.maximum, item.evidence) for item in brief.pay_values] == [
        (70_000, 80_000, [1]), (85_000, 95_000, [2]), (40, 40, [3])]
    assert claims["pay.values"].label == "Pay figures, too few for a band"
    assert claims["pay.values"].posting_ids == ["ad-0", "ad-1", "ad-2"]
    assert (claims["pay.disclosed_share"].numerator, claims["pay.disclosed_share"].denominator) == (3, 8)
    assert brief.recommended_pay.startswith("Too few for a band: USD 70,000–80,000 per year")
    assert "USD 40 per hour" in brief.recommended_pay
    for path, number in numeric_leaves(brief.model_dump(mode="json")):
        assert float(number) in numbers_of(claims[brief.claim_keys[path]]), path
    evidence = [SimpleNamespace(title=j.title, employer=j.company, location=j.location, source=j.source, via=None,
                                published=j.created, date_estimated=False, undated=False, url=j.url) for j in postings]
    assert "- USD 85,000–95,000 per year · [2](#posting-2)" in markdown(brief, evidence)


def test_the_template_summary_cites_a_claim_for_every_number():
    pay = PayRange(currency="USD", interval="1 YEAR", minimum=1_000, maximum=2_000)
    few_paid = build_brief([listing(i, pay if i < 2 else None) for i in range(6)], facts(), {}, [], now=NOW)
    for brief in (sample_brief()[1], few_paid):
        claims = {claim.key: claim for claim in brief.claims}
        assert brief.written_by == "template" and brief.cited and grounded(brief.summary, claims)
        assert "[[" not in plain_text(brief.summary)
