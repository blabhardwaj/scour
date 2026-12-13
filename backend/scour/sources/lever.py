from datetime import datetime, timezone

from .base import DESCRIPTION_LIMIT, stated_mode, JobPosting, PayRange, fetch_jobs, https_url, matching_location, screen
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
        title = item["text"].strip()
        categories = item.get("categories") or {}
        country = item.get("country") or ""
        names = categories.get("allLocations") or [categories.get("location") or ""]
        location = next((found for name in names if (found := matching_location(
            {"location": name, "address": {"postalAddress": {"addressCountry": country}}}, query, place))), None)
        screen(query, place, start, source=self.name, title=title, location=location, raw_location=", ".join(names),
               created=date, company=self.employers[slug], url=item.get("hostedUrl"))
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
            snippet=snippet[:DESCRIPTION_LIMIT] if snippet else None, pay=pay,
            work_mode=stated_mode(item.get("workplaceType")),
        )
