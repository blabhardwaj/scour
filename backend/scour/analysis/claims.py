import re
from typing import Any, Literal

from pydantic import BaseModel, Field

Confidence = Literal["High", "Medium", "Low"]


class Claim(BaseModel):
    key: str
    label: str
    value: float | int | str | dict[str, Any]
    unit: str | None = None
    numerator: int | None = None
    denominator: int | None = None
    formula: str
    confidence: Confidence
    confidence_reason: str
    caveats: list[str] = Field(default_factory=list)
    posting_ids: list[str] = Field(default_factory=list)


class ClaimBook:
    def __init__(self):
        self.claims: dict[str, Claim] = {}

    def add(self, key, **fields):
        self.claims[key] = Claim(key=key, **fields)
        return key

    def unique(self, prefix, text):
        base = f"{prefix}.{slug(text)}"
        key, n = base, 2
        while key in self.claims:
            key, n = f"{base}-{n}", n + 1
        return key

    def numbers(self):
        return set().union(*(numbers_of(claim) for claim in self.claims.values()))


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).casefold()).strip("-")[:60] or "unnamed"


def numbers_of(claim: Claim):
    values = claim.value.values() if isinstance(claim.value, dict) else [claim.value]
    return {float(value) for value in [*values, claim.numerator, claim.denominator]
            if isinstance(value, (int, float)) and not isinstance(value, bool)}
