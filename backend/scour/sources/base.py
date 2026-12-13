from datetime import datetime, timedelta
from functools import lru_cache
import re
import ssl
from threading import Lock
import time
from typing import Literal
from urllib.parse import urlsplit

import certifi
import httpx
from pydantic import BaseModel, ConfigDict, Field

from scour.places import matches_place


LOCATION_ALIASES = {"bangalore": "bengaluru", "tx": "texas"}
COUNTRY_NAMES = {"in": {"in", "ind", "india"}, "us": {"us", "usa", "united states"}}
GENERIC_WORDS = {"senior", "sr", "junior", "jr", "lead", "staff", "principal", "i", "ii", "iii", "iv"}
CACHE_SECONDS = 600
DESCRIPTION_LIMIT = 4000
STATED_MODES = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite", "on site": "onsite",
                "in office": "onsite", "office": "onsite"}
_cache = {}
_cache_lock = Lock()


@lru_cache(maxsize=1)
def tls_context():
    return ssl.create_default_context(cafile=certifi.where())


def http_client():
    return httpx.Client(verify=tls_context())


class JobQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    country: Literal["in", "us"]
    title: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=120)
    max_age_days: int = Field(ge=1, le=90)


class PayRange(BaseModel):
    currency: str
    interval: str
    minimum: float = Field(gt=0, allow_inf_nan=False)
    maximum: float = Field(gt=0, allow_inf_nan=False)


class JobPosting(BaseModel):
    id: str
    title: str
    location: str
    company: str
    snippet: str | None
    created: datetime
    url: str
    pay: PayRange | None
    source: Literal["Ashby", "Greenhouse", "Lever", "Google Jobs"] = "Ashby"
    via: str | None = None
    date_estimated: bool = False
    undated: bool = False
    work_mode: Literal["onsite", "hybrid", "remote"] | None = None


FATES = ("kept", "title_mismatch", "location_mismatch", "too_old", "seniority_mismatch", "work_mode_mismatch",
         "duplicate", "unparseable")


class Dropped(BaseModel):
    source: str
    fate: Literal[FATES]
    reason: str
    title: str | None = None
    company: str | None = None
    location: str | None = None
    url: str | None = None
    created: datetime | None = None


class Drop(Exception):
    def __init__(self, dropped=None):
        super().__init__(dropped.reason if dropped else "ignored")
        self.dropped = dropped


class JobPage(BaseModel):
    query: JobQuery
    postings: list[JobPosting]
    dropped: list[Dropped] = Field(default_factory=list)
    skipped: int = 0
    boards_checked: list[str] = Field(default_factory=list)
    board_errors: dict[str, str] = Field(default_factory=dict)
    board_sources: dict[str, str] = Field(default_factory=dict)
    detail_errors: int = 0
    next_page: str | None = None


class JobsError(Exception):
    def __init__(self, message, *, status_code=503, retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def title_matches(searched, title):
    terms = tokens(searched) - GENERIC_WORDS
    return bool(terms) and terms <= tokens(title)


def missing_words(searched, title):
    return " ".join(sorted((tokens(searched) - GENERIC_WORDS) - tokens(title)))


def screen(query, place, start, *, source, title, location, raw_location, created, company=None, url=None):
    title_ok = title_matches(query.title, title)
    if not title_ok and not location:
        raise Drop()
    wanted = place.label if place is not None else query.location
    if not title_ok:
        fate, reason = "title_mismatch", f"Title '{title}' lacks '{missing_words(query.title, title)}'"
    elif not location:
        fate, reason = "location_mismatch", f"Location '{raw_location or 'not given'}' is not {wanted}"
    elif created is not None and created < start:
        age = (start + timedelta(days=query.max_age_days) - created).days
        fate, reason = "too_old", f"Posted {age} days ago; window {query.max_age_days}"
    else:
        return
    raise Drop(Dropped(source=source, fate=fate, reason=reason, title=title, company=company,
                       location=location or raw_location, url=url, created=created))


def unparseable(source, item, error, company=None):
    title = item.get("title") or item.get("text") if isinstance(item, dict) else None
    return Dropped(source=source, fate="unparseable", reason=str(error)[:200] or type(error).__name__,
                   title=title if isinstance(title, str) else None, company=company)


def location_tokens(text):
    return {LOCATION_ALIASES.get(word, word) for word in tokens(text)}


def matching_location(job, query, place=None):
    primary = (job.get("address") or {}).get("postalAddress") or {}
    places = [(job.get("location") or "", primary)]
    places.extend(
        (place.get("location") or "", place.get("address") or {})
        for place in job.get("secondaryLocations") or []
    )
    requested = location_tokens(query.location)
    allowed = COUNTRY_NAMES[query.country]
    for name, address in places:
        if place is not None:
            if matches_place(place, name, address):
                return name or address.get("addressLocality") or place.label
            continue
        country = (address.get("addressCountry") or "").casefold().strip()
        if country and country not in allowed:
            continue
        parts = [name, address.get("addressLocality"), address.get("addressRegion"), country]
        observed = location_tokens(" ".join(part for part in parts if part))
        observed.update(word for code in allowed for word in tokens(code))
        if requested and requested <= observed:
            return name or address.get("addressLocality") or query.location
    return None


def compensation(job):
    info = job.get("compensation") or {}
    components = info.get("summaryComponents") or []
    salaries = [value for value in components if value.get("compensationType") == "Salary"]
    if len(salaries) != 1:
        return None
    salary = salaries[0]
    try:
        pay = PayRange(currency=salary.get("currencyCode"), interval=salary.get("interval"),
                       minimum=salary.get("minValue"), maximum=salary.get("maxValue"))
    except ValueError:
        return None
    return pay if pay.minimum <= pay.maximum and pay.interval in {"1 YEAR", "1 HOUR"} else None


def https_url(value, host=None):
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("Invalid job URL.")
    if host and url.hostname != host:
        raise ValueError("Unexpected job posting URL.")
    return url


def to_posting(item, company, query, start, place=None):
    if not item.get("isListed", True):
        raise Drop()
    title = item["title"].strip()
    location = matching_location(item, query, place)
    date = datetime.fromisoformat(item["publishedAt"])
    if date.tzinfo is None:
        raise ValueError("Missing publication time zone.")
    screen(query, place, start, source="Ashby", title=title, location=location, raw_location=item.get("location"),
           created=date, company=company, url=item.get("jobUrl"))
    url = https_url(item["jobUrl"], "jobs.ashbyhq.com")
    if not url.path.strip("/"):
        raise ValueError("Unexpected job posting URL.")
    canonical = url._replace(query="", fragment="").geturl().rstrip("/")
    snippet = item.get("descriptionPlain")
    return JobPosting(
        id=canonical, title=title, location=location, company=company,
        created=date, url=canonical, snippet=snippet[:DESCRIPTION_LIMIT] if snippet else None,
        pay=compensation(item), work_mode="remote" if item.get("isRemote") else stated_mode(item.get("workplaceType")),
    )


def fetch_jobs(client, url, params, key="jobs"):
    cache_key = (url, tuple(sorted(params.items())))
    with _cache_lock:
        cached = _cache.get(cache_key)
    if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1], None
    try:
        response = client.get(url, params=params, timeout=10, follow_redirects=False)
        if not response.is_success:
            return [], f"HTTP {response.status_code}"
        body = response.json()
        jobs = body[key] if key else body
        if not isinstance(jobs, list):
            return [], "Unexpected response"
    except httpx.TimeoutException:
        return [], "Request timed out"
    except httpx.TransportError:
        return [], "Connection failed"
    except (KeyError, TypeError, ValueError):
        return [], "Unexpected response"
    with _cache_lock:
        _cache[cache_key] = (time.monotonic(), jobs)
    return jobs, None


def clear_cache():
    with _cache_lock:
        _cache.clear()


def stated_mode(value):
    return STATED_MODES.get(" ".join(str(value or "").replace("_", " ").split()).casefold())
