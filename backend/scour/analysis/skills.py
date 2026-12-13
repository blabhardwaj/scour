import json
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

TAXONOMY = Path(__file__).resolve().parents[1] / "data" / "skills.json"


class Skill(NamedTuple):
    name: str
    category: str


@lru_cache
def taxonomy():
    terms, local = {}, []
    for entry in json.loads(TAXONOMY.read_text(encoding="utf-8")):
        skill = Skill(entry["name"], entry["category"])
        for term in [entry["name"], *entry["aliases"]]:
            terms[term.casefold()] = skill
        if skill.category != "soft":
            local += entry["aliases"] + ([] if entry.get("ambiguous") else [entry["name"]])
    alternation = "|".join(re.escape(term) for term in sorted(set(local), key=len, reverse=True))
    return terms, re.compile(rf"(?<!\w)(?:{alternation})(?![\w+#])", re.IGNORECASE)


def canonical(label):
    return taxonomy()[0].get(" ".join(label.split()).casefold())


def found_in(text):
    terms, pattern = taxonomy()
    return sorted({terms[match.group(0).casefold()].name for match in pattern.finditer(text or "")})
