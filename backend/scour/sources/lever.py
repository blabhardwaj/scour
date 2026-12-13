from datetime import datetime, timezone

from .base import PayRange, JobPosting, title_matches, matching_location, https_url, fetch_jobs
from .ashby import Ashby


LEVER_BASE_URL = "https://api.lever.co/v0/postings"
LEVER_EMPLOYERS = {
    "palantir": "Palantir", "meesho": "Meesho", "zeta": "Zeta", "cred": "CRED", "outreach": "Outreach",
}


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
