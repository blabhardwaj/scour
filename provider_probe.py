import argparse
import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from pydantic import BaseModel, ConfigDict

from jobs import Ashby, JobPage, JobQuery, JobsError, make_search_tool


class SchemaCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: str
    posting_count: int


def probe_ashby():
    queries = [
        JobQuery(country="in", title="Engineer", location="Bengaluru", page=1, page_size=10, max_age_days=30),
        JobQuery(country="us", title="Engineer", location="Austin, TX", page=1, page_size=10, max_age_days=30),
    ]
    summaries = []
    with httpx.Client() as client:
        service = Ashby(client)
        for query in queries:
            try:
                page = service.search(query)
            except JobsError as error:
                summaries.append({"market": query.country, "error": str(error)})
                continue
            summaries.append({
                "market": query.country,
                "location_requested": query.location,
                "matches_on_checked_boards": page.provider_count,
                "boards_checked": page.boards_checked,
                "board_errors": page.board_errors,
                "returned": len(page.postings),
                "invalid_records": page.skipped,
                "with_snippet": sum(bool(posting.snippet) for posting in page.postings),
                "with_location": sum(bool(posting.location) for posting in page.postings),
                "with_comparable_pay": sum(posting.pay is not None for posting in page.postings),
            })
    return summaries


def probe_groq(model):
    def fixture_search(query):
        return JobPage(query=query, provider_count=0, postings=[], skipped=0)

    search = make_search_tool(fixture_search)
    response = model.bind_tools([search], tool_choice=search.name).invoke(
        "Call search_jobs once for data analyst in Austin, TX (country us). "
        "Use page 1, page_size 10 and max_age_days 30."
    )
    if len(response.tool_calls) != 1 or response.tool_calls[0]["name"] != search.name:
        raise ValueError("Expected one search_jobs tool call.")
    arguments = JobQuery.model_validate(response.tool_calls[0]["args"])
    if arguments.country != "us" or "austin" not in arguments.location.casefold():
        raise ValueError("Tool call changed the requested market.")
    page = JobPage.model_validate(search.invoke(response.tool_calls[0]["args"]))
    output = model.with_structured_output(
        SchemaCheck, method="json_schema", strict=True, include_raw=True
    ).invoke(f"Report the outcome as ok and the posting count as {len(page.postings)}.")
    if output["parsed"] != SchemaCheck(outcome="ok", posting_count=0):
        raise ValueError("Unexpected structured output.")
    return {
        "tool_call": arguments.model_dump(),
        "schema_result": output["parsed"].model_dump(),
        "usage": {"tool": response.usage_metadata, "schema": output["raw"].usage_metadata},
    }


def main():
    parser = argparse.ArgumentParser(description="Check provider access without printing keys or job ads.")
    parser.add_argument("provider", choices=("ashby", "groq", "all"), default="all", nargs="?")
    requested = parser.parse_args().provider
    load_dotenv(Path(__file__).with_name(".env"))
    groups = {"ashby": (), "groq": ("GROQ_API_KEY",)}
    report = {}
    ok = True
    for provider, keys in groups.items():
        if requested not in (provider, "all"):
            continue
        settings = {key: os.getenv(key, "").strip() for key in keys}
        missing = [key for key, value in settings.items() if not value]
        if missing:
            report[provider] = {"missing": missing}
            ok = False
            continue
        if provider == "ashby":
            report[provider] = probe_ashby()
            ok = ok and all(item.get("returned", 0) > 0 for item in report[provider])
            continue
        try:
            model = ChatGroq(model=os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b",
                             timeout=20, max_retries=0)
            report[provider] = probe_groq(model)
        except Exception as error:
            report[provider] = {"error": type(error).__name__, "status": getattr(error, "status_code", None)}
            ok = False
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
