from scour.analysis.brief import build_brief
from scour.analysis.titles import group_key, group_titles, split_title
from test_market_brief import NOW, facts, listing

BENGALURU = [
    "Staff Software Engineer- Databricks AI", "Staff Software Engineer, Managed Gateways", "Software Engineer, Payin",
    "Software Engineer, New Grad", "Software Engineer", "Software Engineer 2", "Software Engineer - UI Test",
    "Software Engineer - Enterprise Apps", "Software Engineer (UI) - Winter Intern",
    "Software Development Engineer 3, Samvaad", "Software Development Engineer 3, Infrastructure Security (DevSecOps)",
    "Software Development Engineer 3, Governance, Risk and Compliance",
    "Software Development Engineer 3, Data Infrastructure",
    "Software Development Engineer 3, AI & Application Security", "Software Development Engineer 2, IT Security",
    "Software Development Engineer 2, API", "Software Development Engineer 2, API Platform",
    "Senior Software Engineer, Cortex Tools", "Senior Software Engineer II", "Senior Software Engineer - Systems Engineering",
    "Senior Software Engineer - CPD",
]


def test_titles_reduce_to_their_core_role():
    assert group_key("Software Engineer, Cortex Tools") == "software engineer"
    assert group_key("SDE 2, API") == "software development engineer"
    assert split_title("Senior Data Analyst (Remote)") == ("data analyst", ["senior"])
    assert group_key("Staff Software Engineer- Databricks AI") == "software engineer"
    assert group_key("QA Engineer III") == "qa engineer"
    assert group_key("Full-Stack Developer") == "full stack developer"
    assert group_key("Head of Product") == "head of product"
    assert group_key("Engineering Manager") == "engineering manager"
    assert split_title("Senior / Staff Robotics Security Software Engineer") == (
        "robotics security software engineer", ["senior", "staff"])
    assert group_key("Data Analyst / Scientist") == "data analyst"


def test_bengaluru_fixture_recommends_software_engineer():
    groups, seniority = group_titles(BENGALURU)
    assert [(name, len(members)) for name, members in groups] == [
        ("Software Engineer", 13), ("Software Development Engineer", 8)]
    assert seniority == {"senior": 4, "staff": 2}
    postings = [listing(i, company=f"Employer {i % 7}") for i in range(len(BENGALURU))]
    postings = [posting.model_copy(update={"title": title}) for posting, title in zip(postings, BENGALURU)]
    brief = build_brief(postings, facts(), {}, [], now=NOW)
    assert brief.recommended_title == "Software Engineer"
    assert [(item.label, item.count) for item in brief.title_groups] == [
        ("Software Engineer", 13), ("Software Development Engineer", 8)]
    assert brief.seniority == {"senior": 4, "staff": 2}
    claims = {claim.key: claim for claim in brief.claims}
    assert claims["title.recommended"].numerator == 13 and claims["title.recommended"].denominator == 21
    assert claims["title.group.software-development-engineer"].value == 8
    assert brief.claim_keys["seniority.senior"] == "title.seniority"


def test_display_keeps_acronyms():
    groups, _ = group_titles(["QA Engineer III", "qa engineer", "Sr. iOS Engineer"])
    assert [(name, members) for name, members in groups] == [("QA Engineer", [1, 2]), ("iOS Engineer", [3])]
