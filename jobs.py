from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import unescape
import re
from typing import Literal
from urllib.parse import urlsplit

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field

from locations import matches_place


ASHBY_BASE_URL = "https://api.ashbyhq.com/posting-api/job-board"
EMPLOYERS = {
    "commure": "Commure",
    "kong": "Kong",
    "openai": "OpenAI",
    "sarvam": "Sarvam",
    "saronic": "Saronic",
    "snowflake": "Snowflake",
    "spotdraft": "SpotDraft",
}
GREENHOUSE_BASE_URL = "https://boards-api.greenhouse.io/v1/boards"
GREENHOUSE_EMPLOYERS = {
    "databricks": "Databricks", "stripe": "Stripe", "zyngacareers": "Zynga",
    "rubrik": "Rubrik", "mongodb": "MongoDB",
}
LOCATION_ALIASES = {"bangalore": "bengaluru", "tx": "texas"}
COUNTRY_NAMES = {"in": {"in", "ind", "india"}, "us": {"us", "usa", "united states"}}


class JobQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    country: Literal["in", "us"]
    title: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=120)
    max_age_days: int = Field(ge=1, le=60)
    page: int = Field(ge=1, le=3)
    page_size: int = Field(ge=1, le=50)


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
    source: Literal["Ashby", "Greenhouse"] = "Ashby"


class JobPage(BaseModel):
    query: JobQuery
    provider_count: int = Field(ge=0)
    postings: list[JobPosting]
    skipped: int
    boards_checked: list[str] = Field(default_factory=list)
    board_errors: dict[str, str] = Field(default_factory=dict)
    detail_errors: int = 0
    initial_matches: int | None = None


class JobsError(Exception):
    def __init__(self, message, *, status_code=503, retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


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


def to_posting(item, company, query, start, place=None):
    if not item.get("isListed", True):
        return None
    title = item["title"].strip()
    terms = tokens(query.title)
    if not terms or not terms <= tokens(title):
        return None
    location = matching_location(item, query, place)
    if not location:
        return None
    date = datetime.fromisoformat(item["publishedAt"])
    if date.tzinfo is None:
        raise ValueError("Missing publication time zone.")
    if date < start:
        return None
    url = urlsplit(item["jobUrl"])
    if url.scheme != "https" or url.netloc != "jobs.ashbyhq.com" or not url.path.strip("/"):
        raise ValueError("Unexpected job posting URL.")
    canonical = url._replace(query="", fragment="").geturl().rstrip("/")
    snippet = item.get("descriptionPlain")
    return JobPosting(
        id=canonical, title=title, location=location, company=company,
        created=date, url=canonical, snippet=snippet[:1800] if snippet else None,
        pay=compensation(item),
    )


class Ashby:
    def __init__(self, client: httpx.Client):
        self.client = client

    @property
    def employers(self):
        return EMPLOYERS

    def fetch_board(self, slug):
        return fetch_jobs(self.client, f"{ASHBY_BASE_URL}/{slug}", {"includeCompensation": "true"})

    @staticmethod
    def parse(item, company, query, start, place=None):
        return to_posting(item, company, query, start, place)

    def collect(self, query, place=None):
        start = datetime.now(timezone.utc) - timedelta(days=query.max_age_days)
        postings = []
        checked = []
        errors = {}
        skipped = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            for slug, (jobs, error) in zip(self.employers, pool.map(self.fetch_board, self.employers)):
                company = self.employers[slug]
                if error:
                    errors[company] = error
                    continue
                checked.append(company)
                for item in jobs:
                    try:
                        posting = self.parse(item, company, query, start, place)
                    except (AttributeError, KeyError, TypeError, ValueError):
                        skipped += 1
                        continue
                    if posting:
                        postings.append(posting)
        return postings, checked, errors, skipped

    def search(self, query: JobQuery) -> JobPage:
        return search_boards(query, [self])


def fetch_jobs(client, url, params):
    try:
        response = client.get(url, params=params, timeout=8, follow_redirects=False)
        if not response.is_success:
            return [], f"HTTP {response.status_code}"
        jobs = response.json()["jobs"]
        return (jobs, None) if isinstance(jobs, list) else ([], "Unexpected response")
    except httpx.TimeoutException:
        return [], "Request timed out"
    except httpx.TransportError:
        return [], "Connection failed"
    except (KeyError, TypeError, ValueError):
        return [], "Unexpected response"


class Greenhouse(Ashby):
    @property
    def employers(self):
        return GREENHOUSE_EMPLOYERS

    def fetch_board(self, slug):
        return fetch_jobs(self.client, f"{GREENHOUSE_BASE_URL}/{slug}/jobs", {"content": "true"})

    @staticmethod
    def parse(item, company, query, start, place=None):
        date = datetime.fromisoformat(item["first_published"])
        if date.tzinfo is None or date < start:
            return None
        title = item["title"].strip()
        location = matching_location({"location": item["location"]["name"]}, query, place)
        if not location or not tokens(query.title) or not tokens(query.title) <= tokens(title):
            return None
        url = urlsplit(item["absolute_url"])
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("Invalid job URL.")
        slug = next(key for key, name in GREENHOUSE_EMPLOYERS.items() if name == company)
        if not str(item["id"]).isdigit():
            raise ValueError("Invalid job ID.")
        description = item.get("content") or ""
        text = " ".join(re.sub(r"<[^>]+>", " ", unescape(description)).split())
        return JobPosting(
            id=f"greenhouse:{slug}:{item['id']}", source="Greenhouse",
            title=title, location=location, company=company, created=date,
            url=url._replace(fragment="").geturl(), snippet=text[:1800] or None, pay=None,
        )

    def fetch_pay(self, posting):
        _, slug, job_id = posting.id.split(":")
        try:
            response = self.client.get(f"{GREENHOUSE_BASE_URL}/{slug}/jobs/{job_id}",
                                       params={"pay_transparency": "true"}, timeout=5,
                                       follow_redirects=False)
            if not response.is_success:
                return posting, True
            bands = response.json().get("pay_input_ranges") or []
            if len(bands) != 1:
                return posting, False
            band = bands[0]
            text = " ".join(str(band.get(key) or "") for key in ("title", "blurb")).casefold()
            if re.search(r"\b(hourly|per hour)\b", text):
                interval = "1 HOUR"
            elif re.search(r"\b(annual|annually|per year)\b", text):
                interval = "1 YEAR"
            else:
                interval = "UNSPECIFIED"
            pay = PayRange(currency=band["currency_type"], interval=interval,
                           minimum=band["min_cents"] / 100, maximum=band["max_cents"] / 100)
            if pay.minimum <= pay.maximum:
                posting = posting.model_copy(update={"pay": pay})
            return posting, False
        except (httpx.TransportError, AttributeError, KeyError, TypeError, ValueError):
            return posting, True


def search_boards(query, providers, *, enrich=True, broaden_below=None, place=None):
    collection_query = query if broaden_below is None else query.model_copy(update={"max_age_days": 60})
    postings = {}
    links = set()
    checked = []
    errors = {}
    skipped = 0
    for provider in providers:
        candidates, names, failures, invalid = provider.collect(collection_query, place)
        checked.extend(names)
        errors.update(failures)
        skipped += invalid
        for posting in candidates:
            if posting.id not in postings and posting.url not in links:
                postings[posting.id] = posting
                links.add(posting.url)
    if not checked:
        if errors and all(error == "HTTP 429" for error in errors.values()):
            raise JobsError("Employer boards are rate-limiting requests. Wait before running this search again.",
                            status_code=429)
        raise JobsError("All configured employer boards failed.")
    initial_matches = None
    if broaden_below is not None:
        initial_window = datetime.now(timezone.utc) - timedelta(days=query.max_age_days)
        recent = {key: posting for key, posting in postings.items() if posting.created >= initial_window}
        if len(recent) < broaden_below and len(recent) < len(postings):
            initial_matches = len(recent)
            query = collection_query
        else:
            postings = recent
    ranked = sorted(postings.values(), key=lambda posting: (-posting.created.timestamp(), posting.id))
    offset = (query.page - 1) * query.page_size
    selected = ranked[offset:offset + query.page_size]
    detail_errors = 0
    greenhouse = next((provider for provider in providers if isinstance(provider, Greenhouse)), None)
    if enrich and greenhouse:
        indexes = [index for index, posting in enumerate(selected) if posting.source == "Greenhouse"][:12]
        with ThreadPoolExecutor(max_workers=4) as pool:
            for index, (posting, failed) in zip(indexes, pool.map(greenhouse.fetch_pay, (selected[i] for i in indexes))):
                selected[index] = posting
                detail_errors += failed
    return JobPage(query=query, postings=selected, provider_count=len(ranked), skipped=skipped,
                   boards_checked=checked, board_errors=errors, detail_errors=detail_errors,
                   initial_matches=initial_matches)

def make_search_tool(search):
    @tool("search_jobs", args_schema=JobQuery)
    def search_jobs(country, title, location, max_age_days, page, page_size):
        """Search configured public employer boards for a title and location in the chosen date window."""
        query = JobQuery(country=country, title=title, location=location, max_age_days=max_age_days,
                         page=page, page_size=page_size)
        return search(query).model_dump(mode="json")

    return search_jobs
