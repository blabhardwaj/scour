from datetime import datetime
from html import unescape
import re

from .base import DESCRIPTION_LIMIT, JobPosting, PayRange, fetch_jobs, https_url, matching_location, screen
from .ashby import Ashby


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


class Greenhouse(Ashby):
    name = "Greenhouse"

    @property
    def employers(self):
        return GREENHOUSE_EMPLOYERS

    def fetch_board(self, slug):
        return fetch_jobs(self.client, f"{GREENHOUSE_BASE_URL}/{slug}/jobs", {"content": "true"})

    def parse(self, item, slug, query, start, place=None):
        date = datetime.fromisoformat(item["first_published"])
        if date.tzinfo is None:
            raise ValueError("Missing publication time zone.")
        title = item["title"].strip()
        location = matching_location({"location": item["location"]["name"]}, query, place)
        screen(query, place, start, source=self.name, title=title, location=location,
               raw_location=item["location"]["name"], created=date, company=self.employers[slug],
               url=item.get("absolute_url"))
        url = https_url(item["absolute_url"])
        if not str(item["id"]).isdigit():
            raise ValueError("Invalid job ID.")
        description = item.get("content") or ""
        text = " ".join(re.sub(r"<[^>]+>", " ", unescape(description)).split())
        return JobPosting(
            id=f"greenhouse:{slug}:{item['id']}", source="Greenhouse",
            title=title, location=location, company=self.employers[slug], created=date,
            url=url._replace(fragment="").geturl(), snippet=text[:DESCRIPTION_LIMIT] or None, pay=None,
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
