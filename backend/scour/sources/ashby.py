from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

from .base import Drop, fetch_jobs, to_posting, unparseable


ASHBY_BASE_URL = "https://api.ashbyhq.com/posting-api/job-board"
EMPLOYERS = {
    "commure": "Commure", "kong": "Kong", "openai": "OpenAI", "sarvam": "Sarvam",
    "saronic": "Saronic", "snowflake": "Snowflake", "spotdraft": "SpotDraft", "notion": "Notion",
    "linear": "Linear", "ramp": "Ramp", "vanta": "Vanta", "perplexity": "Perplexity",
    "cohere": "Cohere", "clickup": "ClickUp", "sierra": "Sierra", "harvey": "Harvey", "replit": "Replit",
}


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
        postings, checked, errors, dropped = [], [], {}, []
        with ThreadPoolExecutor(max_workers=8) as pool:
            for slug, (jobs, error) in zip(self.employers, pool.map(self.fetch_board, self.employers)):
                company = self.employers[slug]
                if error:
                    errors[company] = error
                    continue
                checked.append(company)
                for item in jobs:
                    try:
                        postings.append(self.parse(item, slug, query, start, place))
                    except Drop as drop:
                        if drop.dropped:
                            dropped.append(drop.dropped)
                    except (AttributeError, KeyError, TypeError, ValueError) as error:
                        dropped.append(unparseable(self.name, item, error, company))
        return postings, checked, errors, dropped
