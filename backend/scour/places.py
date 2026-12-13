from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata


COUNTRIES = {"in": "India", "us": "United States"}
ALIASES = {
    "bengaluru": ("Bangalore",),
    "mumbai": ("Bombay",),
    "chennai": ("Madras",),
    "kolkata": ("Calcutta",),
    "new york city": ("New York", "NYC"),
}


def normalise(value):
    plain = "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", plain.casefold()))


@dataclass(frozen=True)
class Place:
    id: str
    kind: str
    name: str
    region: str
    country: str
    region_code: str
    population: int
    aliases: tuple[str, ...]

    @property
    def label(self):
        return ", ".join(filter(None, (self.name, self.region, COUNTRIES[self.country])))

    @property
    def names(self):
        equivalents = ALIASES.get(normalise(self.name), ())
        if self.country == "in" and normalise(self.name) == "bangalore":
            equivalents = ("Bengaluru",)
        return (self.name, *self.aliases, *equivalents)

    def public(self):
        return {"id": self.id, "label": self.label, "kind": self.kind}


with Path(__file__).with_name("data").joinpath("places.json").open(encoding="utf-8") as source:
    PLACES = {row[0]: Place(*row[:-1], tuple(row[-1])) for row in json.load(source)}

REGIONS = {
    country: [place for place in PLACES.values() if place.kind == "region" and place.country == country]
    for country in COUNTRIES
}
CITY_REGIONS = {}
for place in PLACES.values():
    if place.kind == "city":
        for name in place.names:
            CITY_REGIONS.setdefault((place.country, normalise(name)), set()).add(place.region_code)

SEARCH_INDEX = [
    (place, tuple(normalise(name) for name in place.names),
     normalise(" ".join((place.label, " ".join(place.names), place.region_code))).split())
    for place in PLACES.values()
]


def suggest(value, limit=8):
    query = normalise(value)
    if len(query) < 2:
        return []
    terms = query.split()
    matches = []
    for place, names, searchable in SEARCH_INDEX:
        if not all(any(word.startswith(term) for word in searchable) for term in terms):
            continue
        score = 0 if query in names else 1 if any(name.startswith(query) for name in names) else 2
        matches.append((score, -place.population, place.label, place))
    matches.sort(key=lambda item: item[:3])
    return [place.public() for _, _, _, place in matches[:limit]]


def resolve_exact(value):
    query = normalise(value)
    candidates = []
    for place, names, _ in SEARCH_INDEX:
        if not any(query == name or query.startswith(name + " ") for name in names):
            continue
        regions = (place.region, place.region_code) if place.kind == "city" else ("",)
        countries = (("", "US", "USA", "United States") if place.country == "us"
                     else ("", "IN", "India"))
        variants = {normalise(" ".join((name, region, country)))
                    for name in names for region in ("", *regions) for country in countries}
        if query in variants:
            candidates.append(place)
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise ValueError("Several places match this location. Edit the request and select the correct city or region.")
    raise ValueError("Choose a supported city or region in India or the United States.")


def contains_phrase(haystack, needle):
    return f" {normalise(needle)} " in f" {haystack} "


def matches_place(place, name, address):
    country = (address.get("addressCountry") or "").casefold().strip()
    aliases = {"in": {"in", "ind", "india"}, "us": {"us", "usa", "united states"}}
    if country and country not in aliases[place.country]:
        return False
    text = normalise(" ".join(filter(None, (name, address.get("addressLocality")))))
    region_info = normalise(address.get("addressRegion") or "")
    codes = set(re.findall(r"(?<![A-Za-z])([A-Z]{2})(?![A-Za-z])", name))
    candidates = REGIONS[place.country]
    regions = {region.region_code for region in candidates
               if contains_phrase(text, region.name)
               or region_info in {normalise(region.name), normalise(region.region_code)}
               or (place.country == "us" and region.region_code in codes)}
    if place.kind == "region":
        return place.region_code in regions
    if not any(contains_phrase(text, city) for city in place.names):
        return False
    if regions:
        return place.region_code in regions
    return all(len(CITY_REGIONS.get((place.country, normalise(city)), ())) <= 1 for city in place.names)
