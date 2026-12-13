from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha1
import os
from html import unescape
import re
from threading import Lock
import time
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from locations import matches_place


ASHBY_BASE_URL = "https://api.ashbyhq.com/posting-api/job-board"
EMPLOYERS = {
    "commure": "Commure", "kong": "Kong", "openai": "OpenAI", "sarvam": "Sarvam",
    "saronic": "Saronic", "snowflake": "Snowflake", "spotdraft": "SpotDraft", "notion": "Notion",
    "linear": "Linear", "ramp": "Ramp", "vanta": "Vanta", "perplexity": "Perplexity",
    "cohere": "Cohere", "clickup": "ClickUp", "sierra": "Sierra", "harvey": "Harvey", "replit": "Replit",
}
GREENHOUSE_BASE_URL = "https://boards-api.greenhouse.io/v1/boards"
GREENHOUSE_EMPLOYERS = {
    "databricks": "Databricks", "stripe": "Stripe", "zyngacareers": "Zynga", "rubrik": "Rubrik",
    "mongodb": "MongoDB", "airbnb": "Airbnb", "doordashusa": "DoorDash", "robinhood": "Robinhood",
    "coinbase": "Coinbase", "discord": "Discord", "figma": "Figma", "gitlab": "GitLab", "okta": "Okta",
    "cloudflare": "Cloudflare", "datadog": "Datadog", "elastic": "Elastic", "twilio": "Twilio",
    "toast": "Toast", "samsara": "Samsara", "airtable": "Airtable", "instacart": "Instacart",
    "pinterest": "Pinterest", "lyft": "Lyft", "reddit": "Reddit", "dropbox": "Dropbox", "groww": "Groww",
    "druva": "Druva", "zscaler": "Zscaler", "gusto": "Gusto", "brex": "Brex", "asana": "Asana",
    "affirm": "Affirm", "squarespace": "Squarespace", "duolingo": "Duolingo", "anthropic": "Anthropic",
    "sumologic": "Sumo Logic", "hackerrank": "HackerRank",
}
LEVER_BASE_URL = "https://api.lever.co/v0/postings"
LEVER_EMPLOYERS = {
    "palantir": "Palantir", "meesho": "Meesho", "zeta": "Zeta", "cred": "CRED", "outreach": "Outreach",
}
SERPAPI_URL = "https://serpapi.com/search.json"


def serpapi_key():
    return os.getenv("SERPAPI_API_KEY", "").strip()
LOCATION_ALIASES = {"bangalore": "bengaluru", "tx": "texas"}
COUNTRY_NAMES = {"in": {"in", "ind", "india"}, "us": {"us", "usa", "united states"}}
GENERIC_WORDS = {"senior", "sr", "junior", "jr", "lead", "staff", "principal", "i", "ii", "iii", "iv"}
CACHE_SECONDS = 600
_cache = {}
_cache_lock = Lock()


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


class JobPage(BaseModel):
    query: JobQuery
    postings: list[JobPosting]
    skipped: int = 0
    boards_checked: list[str] = Field(default_factory=list)
    board_errors: dict[str, str] = Field(default_factory=dict)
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
        return None
    title = item["title"].strip()
    if not title_matches(query.title, title):
        return None
    location = matching_location(item, query, place)
    if not location:
        return None
    date = datetime.fromisoformat(item["publishedAt"])
    if date.tzinfo is None:
        raise ValueError("Missing publication time zone.")
    if date < start:
        return None
    url = https_url(item["jobUrl"], "jobs.ashbyhq.com")
    if not url.path.strip("/"):
        raise ValueError("Unexpected job posting URL.")
    canonical = url._replace(query="", fragment="").geturl().rstrip("/")
    snippet = item.get("descriptionPlain")
    return JobPosting(
        id=canonical, title=title, location=location, company=company,
        created=date, url=canonical, snippet=snippet[:1800] if snippet else None,
        pay=compensation(item),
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


class Ashby:
    name = "Ashby"

    def __init__(self, client: httpx.Client):
        self.client = client

    @property
    def employers(self):
        return EMPLOYERS

    def fetch_board(self, slug):
        return fetch_jobs(self.client, f"{ASHBY_BASE_URL}/{slug}", {"includeCompensation": "true"})

    def parse(self, item, slug, query, start, place=None):
        return to_posting(item, self.employers[slug], query, start, place)

    def collect(self, query, place=None):
        start = datetime.now(timezone.utc) - timedelta(days=query.max_age_days)
        postings, checked, errors, skipped = [], [], {}, 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            for slug, (jobs, error) in zip(self.employers, pool.map(self.fetch_board, self.employers)):
                company = self.employers[slug]
                if error:
                    errors[company] = error
                    continue
                checked.append(company)
                for item in jobs:
                    try:
                        posting = self.parse(item, slug, query, start, place)
                    except (AttributeError, KeyError, TypeError, ValueError):
                        skipped += 1
                        continue
                    if posting:
                        postings.append(posting)
        return postings, checked, errors, skipped


class Greenhouse(Ashby):
    name = "Greenhouse"

    @property
    def employers(self):
        return GREENHOUSE_EMPLOYERS

    def fetch_board(self, slug):
        return fetch_jobs(self.client, f"{GREENHOUSE_BASE_URL}/{slug}/jobs", {"content": "true"})

    def parse(self, item, slug, query, start, place=None):
        date = datetime.fromisoformat(item["first_published"])
        if date.tzinfo is None or date < start:
            return None
        title = item["title"].strip()
        location = matching_location({"location": item["location"]["name"]}, query, place)
        if not location or not title_matches(query.title, title):
            return None
        url = https_url(item["absolute_url"])
        if not str(item["id"]).isdigit():
            raise ValueError("Invalid job ID.")
        description = item.get("content") or ""
        text = " ".join(re.sub(r"<[^>]+>", " ", unescape(description)).split())
        return JobPosting(
            id=f"greenhouse:{slug}:{item['id']}", source="Greenhouse",
            title=title, location=location, company=self.employers[slug], created=date,
            url=url._replace(fragment="").geturl(), snippet=text[:1800] or None, pay=None,
        )

    def fetch_pay(self, posting):
        _, slug, job_id = posting.id.split(":")
        jobs, error = fetch_jobs(self.client, f"{GREENHOUSE_BASE_URL}/{slug}/jobs/{job_id}",
                                 {"pay_transparency": "true"}, key="pay_input_ranges")
        if error == "Unexpected response":
            return posting, False
        if error:
            return posting, True
        try:
            if len(jobs) != 1:
                return posting, False
            band = jobs[0]
            text = " ".join(str(band.get(key) or "") for key in ("title", "blurb")).casefold()
            if re.search(r"\b(hourly|per hour)\b", text):
                interval = "1 HOUR"
            elif re.search(r"\b(annual|annually|per year)\b", text):
                interval = "1 YEAR"
            else:
                interval = "UNSPECIFIED"
            pay = PayRange(currency=band["currency_type"], interval=interval,
                           minimum=band["min_cents"] / 100, maximum=band["max_cents"] / 100)
        except (AttributeError, KeyError, TypeError, ValueError):
            return posting, True
        if pay.minimum <= pay.maximum:
            posting = posting.model_copy(update={"pay": pay})
        return posting, False


LEVER_INTERVALS = {"per-year-salary": "1 YEAR", "per-hour-wage": "1 HOUR", "per-month-salary": "1 MONTH"}


class Lever(Ashby):
    name = "Lever"

    @property
    def employers(self):
        return LEVER_EMPLOYERS

    def fetch_board(self, slug):
        return fetch_jobs(self.client, f"{LEVER_BASE_URL}/{slug}", {"mode": "json"}, key=None)

    def parse(self, item, slug, query, start, place=None):
        date = datetime.fromtimestamp(item["createdAt"] / 1000, tz=timezone.utc)
        if date < start:
            return None
        title = item["text"].strip()
        if not title_matches(query.title, title):
            return None
        categories = item.get("categories") or {}
        country = item.get("country") or ""
        names = categories.get("allLocations") or [categories.get("location") or ""]
        location = next((found for name in names if (found := matching_location(
            {"location": name, "address": {"postalAddress": {"addressCountry": country}}}, query, place))), None)
        if not location:
            return None
        url = https_url(item["hostedUrl"], "jobs.lever.co")
        salary = item.get("salaryRange") or {}
        pay = None
        if salary.get("interval") in LEVER_INTERVALS:
            pay = PayRange(currency=salary["currency"], interval=LEVER_INTERVALS[salary["interval"]],
                           minimum=salary["min"], maximum=salary["max"])
            pay = pay if pay.minimum <= pay.maximum else None
        snippet = item.get("descriptionPlain") or item.get("openingPlain")
        return JobPosting(
            id=f"lever:{slug}:{item['id']}", source="Lever", title=title, location=location,
            company=self.employers[slug], created=date, url=url._replace(fragment="").geturl(),
            snippet=snippet[:1800] if snippet else None, pay=pay,
        )


def search_boards(query, providers, *, enrich=True, place=None):
    postings = {}
    links = set()
    checked = []
    errors = {}
    skipped = 0
    for provider in providers:
        candidates, names, failures, invalid = provider.collect(query, place)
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
    ranked = sorted(postings.values(), key=lambda posting: (-posting.created.timestamp(), posting.id))
    detail_errors = 0
    greenhouse = next((provider for provider in providers if isinstance(provider, Greenhouse)), None)
    if enrich and greenhouse:
        indexes = [index for index, posting in enumerate(ranked) if posting.source == "Greenhouse"][:20]
        with ThreadPoolExecutor(max_workers=4) as pool:
            for index, (posting, failed) in zip(indexes, pool.map(greenhouse.fetch_pay, (ranked[i] for i in indexes))):
                ranked[index] = posting
                detail_errors += failed
    return JobPage(query=query, postings=ranked, skipped=skipped, boards_checked=checked,
                   board_errors=errors, detail_errors=detail_errors)


AGE = re.compile(r"(\d+|an?)\+?\s*(minute|hour|day|week|month)s?\s+ago", re.I)
UNIT_DAYS = {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30}
PAY_PERIODS = {"year": "1 YEAR", "hour": "1 HOUR", "month": "1 MONTH"}


def posted_date(text, now):
    match = AGE.search(text or "")
    if not match:
        return None
    amount = 1 if match[1].casefold() in {"a", "an"} else int(match[1])
    return now - timedelta(days=amount * UNIT_DAYS[match[2].casefold()])


def pay_from_text(text, country):
    if not text:
        return None
    lowered = text.casefold().replace(",", "")
    currency = "INR" if "₹" in text or "inr" in lowered or "lakh" in lowered else "USD" if "$" in text else None
    if currency is None and not re.search(r"[€£¥]|\b(eur|gbp|aud|cad|sgd)\b", lowered):
        currency = {"in": "INR", "us": "USD"}[country]
    period = next((value for word, value in PAY_PERIODS.items() if re.search(rf"\b(a|an|per)\s+{word}", lowered)), None)
    if currency is None or period is None or country != {"INR": "in", "USD": "us"}[currency]:
        return None
    scale = {"k": 1e3, "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "lpa": 1e5, "m": 1e6, "cr": 1e7, "crore": 1e7}
    values = re.findall(r"(\d+(?:\.\d+)?)\s*(k|lakhs?|lpa|l|m|crore|cr)?\b", lowered)
    if not values or len(values) > 2:
        return None
    shared = next((unit for _, unit in reversed(values) if unit), "")
    amounts = [float(number) * scale.get(unit or shared, 1) for number, unit in values]
    if period == "1 YEAR" and max(amounts) < 1000:
        return None
    try:
        return PayRange(currency=currency, interval=period, minimum=min(amounts), maximum=max(amounts))
    except ValueError:
        return None


class GoogleJobs:
    name = "Google Jobs"

    def __init__(self, client: httpx.Client, api_key: str):
        self.client = client
        self.api_key = api_key

    def search(self, query, place, page_token=None, now=None):
        now = now or datetime.now(timezone.utc)
        params = {"engine": "google_jobs", "q": f"{query.title} {place.name if place else query.location}",
                  "gl": query.country, "hl": "en", "api_key": self.api_key}
        if page_token:
            params["next_page_token"] = page_token
        try:
            response = self.client.get(SERPAPI_URL, params=params, timeout=30, follow_redirects=False)
            body = response.json()
        except httpx.TimeoutException:
            raise JobsError("Google Jobs search timed out. Run the search again.", status_code=504) from None
        except (httpx.TransportError, ValueError):
            raise JobsError("Could not reach the Google Jobs search service.") from None
        error = body.get("error") if isinstance(body, dict) else "Unexpected response"
        if response.status_code == 429:
            raise JobsError("The Google Jobs search quota is used up. Wait or continue with employer boards.",
                            status_code=429)
        if response.status_code in {401, 403}:
            raise JobsError("The web search service rejected the SerpApi key. Check the local key.")
        if error and "hasn't returned any results" in str(error):
            return JobPage(query=query, postings=[], boards_checked=[self.name])
        if error or not response.is_success:
            raise JobsError("The Google Jobs search failed. Run the search again.", status_code=502)
        start = now - timedelta(days=query.max_age_days)
        postings, skipped = [], 0
        for item in body.get("jobs_results") or []:
            try:
                posting = self.parse(item, query, start, place, now)
            except (AttributeError, KeyError, TypeError, ValueError):
                skipped += 1
                continue
            if posting:
                postings.append(posting)
        token = (body.get("serpapi_pagination") or {}).get("next_page_token")
        return JobPage(query=query, postings=postings, skipped=skipped, boards_checked=[self.name],
                       next_page=token)

    @staticmethod
    def parse(item, query, start, place, now):
        title = item["title"].strip()
        if not title_matches(query.title, title):
            return None
        location = matching_location({"location": item.get("location") or ""}, query, place)
        if not location:
            return None
        details = item.get("detected_extensions") or {}
        created = posted_date(details.get("posted_at"), now)
        undated = created is None
        created = created or now
        if created < start:
            return None
        links = [option.get("link") for option in item.get("apply_options") or []] + [item.get("share_link")]
        url = next((https_url(link) for link in links if link and urlsplit(link).scheme == "https"), None)
        if url is None:
            raise ValueError("Missing job link.")
        via = re.sub(r"^via\s+", "", item.get("via") or "", flags=re.I).strip() or None
        return JobPosting(
            id="google:" + sha1(item["job_id"].encode()).hexdigest()[:16], source="Google Jobs", via=via,
            title=title, location=location, company=item["company_name"].strip(), created=created,
            date_estimated=not undated, undated=undated, url=url._replace(fragment="").geturl(),
            snippet=(item.get("description") or "")[:1800] or None,
            pay=pay_from_text(details.get("salary"), query.country),
        )
