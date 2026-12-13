from concurrent.futures import ThreadPoolExecutor

from .base import JobPage, JobsError
from .greenhouse import Greenhouse


def search_boards(query, providers, *, enrich=True, place=None):
    postings = {}
    links = set()
    checked = []
    errors = {}
    owners = {}
    dropped = []
    for provider in providers:
        candidates, names, failures, lost = provider.collect(query, place)
        checked.extend(names)
        errors.update(failures)
        owners.update({board: provider.name for board in [*names, *failures]})
        dropped.extend(lost)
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
    skipped = sum(item.fate == "unparseable" for item in dropped)
    return JobPage(query=query, postings=ranked, dropped=dropped, skipped=skipped, boards_checked=checked,
                   board_errors=errors, board_sources=owners, detail_errors=detail_errors)
