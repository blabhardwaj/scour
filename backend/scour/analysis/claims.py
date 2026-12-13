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
    return {float(number) for number in [*numbers_in_value(claim.value), claim.numerator, claim.denominator]
            if number is not None}


def numbers_in_value(value):
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [number for item in items for number in numbers_in_value(item)]
