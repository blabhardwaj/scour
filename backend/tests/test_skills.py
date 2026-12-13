import json

from scour.analysis.brief import BatchResult, Mentions, SkillBatch, build_brief, extract_batch
from scour.analysis.skills import canonical, found_in, taxonomy
from test_market_brief import NOW, FakeExtractor, facts, listing


class Labels(FakeExtractor):
    def __init__(self, labels):
        super().__init__()
        self.labels = labels

    def answer(self, messages):
        batch = json.loads(messages[-1][1])
        return SkillBatch(postings=[Mentions(posting_id=item["posting_id"], skills=self.labels[item["posting_id"]])
                                    for item in batch])


def test_taxonomy_is_large_and_aliases_resolve():
    terms, _ = taxonomy()
    assert len({skill.name for skill in terms.values()}) >= 300
    assert canonical("postgres").name == "PostgreSQL" and canonical(" PYTHON ").name == "Python"
    assert canonical("k8s").name == "Kubernetes" and canonical("Data visualization").name == "Data visualisation"
    assert canonical("Snowflakes DB") is None


def test_local_matching_skips_ambiguous_words_and_soft_skills():
    text = "We use Golang, Postgres and React.js with JavaScript. Excel in teamwork and communication. Go home."
    assert found_in(text) == ["Go", "JavaScript", "PostgreSQL", "React"]
    assert found_in("Advanced Excel and C++ or C#; .NET is a plus") == [".NET", "C#", "C++", "Excel"]


def test_model_labels_are_normalised_and_full_text_adds_listed_skills():
    labels = {1: ["python", "Teamwork", "Snowflakes DB"], 2: ["PYTHON", "snowflakes db"]}
    batch = {1: "python, teamwork and Snowflakes DB.", 2: "PYTHON and snowflakes db."}
    full = {1: batch[1] + " Later in the ad: Kubernetes and Terraform.", 2: batch[2]}
    result = extract_batch(batch, Labels(labels), full=full)
    assert result.mentions == {1: ["Kubernetes", "Python", "Snowflakes DB", "Terraform"],
                               2: ["Python", "snowflakes db"]}


def test_casing_duplicates_merge_and_unknown_labels_need_two_ads():
    postings = [listing(i) for i in range(4)]
    batches = {0: BatchResult(fallback=False, mentions={
        1: ["Python", "Snowflakes DB", "Quantum Widgets"], 2: ["python", "snowflakes db"], 3: ["PYTHON"], 4: []}),
    }
    brief = build_brief(postings, facts(), batches, [1, 2, 3, 4], now=NOW)
    assert [(item.label, item.count) for item in brief.skills] == [("Python", 3), ("Snowflakes DB", 2)]
    claims = {claim.key: claim for claim in brief.claims}
    assert "Not in the skill list" in claims["skill.snowflakes-db"].caveats[-1]
    assert not any(key.startswith("skill.quantum") for key in claims)
