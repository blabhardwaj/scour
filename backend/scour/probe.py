import argparse
import json
import os

import httpx
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from pydantic import BaseModel, ConfigDict

from scour.agent.graph import BoardArgs, search_company_boards
from scour.sources import Ashby, GoogleJobs, Greenhouse, JobQuery, JobsError, Lever, search_boards
from scour import REPO
from scour.places import PLACES


class SchemaCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: str
    posting_count: int


MARKETS = {"Bengaluru": "1277333", "Austin": "4671654"}


def probe_boards(title="Engineer"):
    summaries = []
    with httpx.Client() as client:
        for name, place_id in MARKETS.items():
            place = PLACES[place_id]
            query = JobQuery(country=place.country, title=title, location=place.label, max_age_days=30)
            try:
                page = search_boards(query, [Ashby(client), Greenhouse(client), Lever(client)], place=place)
            except JobsError as error:
                summaries.append({"market": name, "error": str(error)})
                continue
            summaries.append({
                "market": name, "returned": len(page.postings), "boards_checked": len(page.boards_checked),
                "board_errors": page.board_errors, "invalid_records": page.skipped,
                "with_pay": sum(posting.pay is not None for posting in page.postings),
            })
    return summaries


def probe_web(key, title="Data analyst"):
    summaries = []
    with httpx.Client() as client:
        for name, place_id in MARKETS.items():
            place = PLACES[place_id]
            query = JobQuery(country=place.country, title=title, location=place.label, max_age_days=30)
            try:
                page = GoogleJobs(client, key).search(query, place)
            except JobsError as error:
                summaries.append({"market": name, "error": str(error)})
                continue
            summaries.append({
                "market": name, "returned": len(page.postings), "skipped": page.skipped,
                "via": sorted({posting.via or "" for posting in page.postings}),
                "with_pay": sum(posting.pay is not None for posting in page.postings),
            })
    return summaries


def probe_groq(model):
    response = model.bind_tools([search_company_boards], tool_choice="required").invoke(
        "Call search_company_boards once for the title data analyst with max_age_days 30."
    )
    if len(response.tool_calls) != 1 or response.tool_calls[0]["name"] != search_company_boards.name:
        raise ValueError("Expected one search_company_boards tool call.")
    arguments = BoardArgs.model_validate(response.tool_calls[0]["args"])
    output = model.with_structured_output(
        SchemaCheck, method="json_schema", strict=True, include_raw=True
    ).invoke("Report the outcome as ok and the posting count as 0.")
    if output["parsed"] != SchemaCheck(outcome="ok", posting_count=0):
        raise ValueError("Unexpected structured output.")
    return {
        "tool_call": arguments.model_dump(),
        "schema_result": output["parsed"].model_dump(),
        "usage": {"tool": response.usage_metadata, "schema": output["raw"].usage_metadata},
    }


def main():
    parser = argparse.ArgumentParser(description="Check provider access without printing keys or job ads.")
    parser.add_argument("provider", choices=("boards", "web", "groq", "all"), default="all", nargs="?")
    requested = parser.parse_args().provider
    load_dotenv(REPO / ".env")
    groups = {"boards": (), "web": ("SERPAPI_API_KEY",), "groq": ("GROQ_API_KEY",)}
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
        try:
            if provider == "boards":
                report[provider] = probe_boards()
            elif provider == "web":
                report[provider] = probe_web(settings["SERPAPI_API_KEY"])
            else:
                model = ChatGroq(model=os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b", timeout=20, max_retries=0)
                report[provider] = probe_groq(model)
        except Exception as error:
            report[provider] = {"error": type(error).__name__, "status": getattr(error, "status_code", None)}
            ok = False
            continue
        if provider != "groq":
            ok = ok and all(item.get("returned", 0) > 0 for item in report[provider])
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
