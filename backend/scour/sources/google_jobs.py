from datetime import datetime, timedelta, timezone
from hashlib import sha1
import os
import re
from urllib.parse import urlsplit

import httpx

from .base import (DESCRIPTION_LIMIT, Drop, JobPage, JobPosting, JobsError, PayRange, https_url, matching_location,
                   screen, unparseable)


SERPAPI_URL = "https://serpapi.com/search.json"


def serpapi_key():
    return os.getenv("SERPAPI_API_KEY", "").strip()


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
        postings, dropped = [], []
        for item in body.get("jobs_results") or []:
            try:
                postings.append(self.parse(item, query, start, place, now))
            except Drop as drop:
                if drop.dropped:
                    dropped.append(drop.dropped)
            except (AttributeError, KeyError, TypeError, ValueError) as error:
                dropped.append(unparseable(self.name, item, error, item.get("company_name")))
        token = (body.get("serpapi_pagination") or {}).get("next_page_token")
        skipped = sum(item.fate == "unparseable" for item in dropped)
        return JobPage(query=query, postings=postings, dropped=dropped, skipped=skipped, boards_checked=[self.name],
                       next_page=token)

    @staticmethod
    def parse(item, query, start, place, now):
        title = item["title"].strip()
        location = matching_location({"location": item.get("location") or ""}, query, place)
        details = item.get("detected_extensions") or {}
        created = posted_date(details.get("posted_at"), now)
        undated = created is None
        created = created or now
        screen(query, place, start, source="Google Jobs", title=title, location=location,
               raw_location=item.get("location"), created=created, company=item.get("company_name"),
               url=item.get("share_link"))
        links = [option.get("link") for option in item.get("apply_options") or []] + [item.get("share_link")]
        url = next((https_url(link) for link in links if link and urlsplit(link).scheme == "https"), None)
        if url is None:
            raise ValueError("Missing job link.")
        via = re.sub(r"^via\s+", "", item.get("via") or "", flags=re.I).strip() or None
        return JobPosting(
            id="google:" + sha1(item["job_id"].encode()).hexdigest()[:16], source="Google Jobs", via=via,
            title=title, location=location, company=item["company_name"].strip(), created=created,
            date_estimated=not undated, undated=undated, url=url._replace(fragment="").geturl(),
            snippet=(item.get("description") or "")[:DESCRIPTION_LIMIT] or None,
            pay=pay_from_text(details.get("salary"), query.country),
            work_mode="remote" if details.get("work_from_home") else None,
        )
