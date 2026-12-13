from scour.analysis.brief import build_brief
from scour.analysis.channels import channel_of
from test_market_brief import NOW, facts, listing

VIA = ["LinkedIn", "LinkedIn", "LinkedIn", "Naukri.com", "Naukri.com", "Careers At Acme", "Acme Jobs", "Some Job Site", None]


def google(i, via, company="Acme"):
    return listing(i, company=company).model_copy(update={"source": "Google Jobs", "via": via})


def test_google_jobs_listing_sites_become_channel_shares_that_add_up():
    postings = [google(i, via, "Acme" if i in (5, 6) else f"Employer {i}") for i, via in enumerate(VIA)]
    postings += [listing(20).model_copy(update={"source": "Greenhouse"}), listing(21)]
    assert [channel_of(p) for p in postings] == [
        "LinkedIn", "LinkedIn", "LinkedIn", "Naukri", "Naukri", "Company site", "Company site", "Other sites",
        "Other sites", "Company site", "Company site"]
    brief = build_brief(postings, facts(), {}, [], now=NOW, ids=[f"ad-{i}" for i in range(len(postings))])
    assert [(item.label, item.count) for item in brief.channels] == [
        ("Company site", 4), ("LinkedIn", 3), ("Naukri", 2), ("Other sites", 2)]
    assert sum(item.count for item in brief.channels) == brief.matched_postings == 11
    claims = {claim.key: claim for claim in brief.claims}
    assert claims["channel.linkedin"].posting_ids == ["ad-0", "ad-1", "ad-2"]
    assert claims["channel.naukri"].formula == "Ads listed on Naukri ÷ ads kept (18%)"
    assert brief.claim_keys["channels.1.count"] == "channel.linkedin"


def test_boards_named_like_careers_pages_still_count_as_boards():
    assert channel_of(google(1, "EFinancialCareers", "Deloitte")) == "eFinancialCareers"
    assert channel_of(google(2, "CareerBuilder", "Elastic")) == "CareerBuilder"
    assert channel_of(google(3, "EY Careers", "EY")) == "Company site"
    assert channel_of(google(4, "Talents By Vaia", "Cisco")) == "Vaia"
