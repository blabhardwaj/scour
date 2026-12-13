from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest

from scour import sources as jobs
from scour.agent.graph import Deps
from scour.sources import JobPosting

NOW = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
USAGE = {"input_tokens": 100, "output_tokens": 20}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    jobs.clear_cache()
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.setenv("KEEPSAKE_URL", "")
    monkeypatch.setenv("KEEPSAKE_HOOK_TOKEN", "")
    yield
    jobs.clear_cache()


class FakeModel:
    def __init__(self, structured=None, tool_rounds=None):
        self.structured = {name: list(value) if isinstance(value, list) else value
                           for name, value in (structured or {}).items()}
        self.tool_rounds = list(tool_rounds or [])
        self.prompts = []
        self.bound = []

    def with_structured_output(self, schema, **config):
        assert config.get("method") == "json_schema" and config.get("strict") is True
        model = self

        class Runner:
            def invoke(self, messages):
                model.prompts.append((schema.__name__, messages))
                if schema.__name__ == "RoundCalls" and "RoundCalls" not in model.structured:
                    return model.round_calls(schema, messages, config)
                answer = model.structured.get(schema.__name__)
                if isinstance(answer, list):
                    answer = answer.pop(0) if answer else None
                if callable(answer) and not isinstance(answer, type):
                    answer = answer(messages)
                if isinstance(answer, Exception):
                    raise answer
                if answer is None:
                    raise ValueError("No fake answer.")
                parsed = schema.model_validate(answer) if isinstance(answer, dict) else answer
                if config.get("include_raw"):
                    return {"raw": SimpleNamespace(usage_metadata=USAGE), "parsed": parsed, "parsing_error": None}
                return parsed

        return Runner()

    def round_calls(self, schema, messages, config):
        self.bound.append(json.loads(messages[-1][1])["tools_available"])
        calls = self.tool_rounds.pop(0) if self.tool_rounds else []
        if isinstance(calls, Exception):
            raise calls
        parsed = schema(calls=[{"tool": name, "title": args.get("title", ""), "max_age_days": args.get("max_age_days", 30),
                                "page": args.get("page", 1)} for name, args in calls])
        if config.get("include_raw"):
            return {"raw": SimpleNamespace(usage_metadata=USAGE), "parsed": parsed, "parsing_error": None}
        return parsed


def posting(index, title="Data analyst", company=None, days=1, snippet="Python and SQL reporting.", pay=None,
            source="Greenhouse", location="Bengaluru, Karnataka"):
    from datetime import timedelta
    return JobPosting(id=f"{source.lower()}:{index}", title=title, location=location,
                      company=company or f"Employer {index}", snippet=snippet, created=NOW - timedelta(days=days),
                      url=f"https://example.test/jobs/{source.lower()}/{index}", pay=pay, source=source)


class FakeBoards:
    name = "Fake"

    def __init__(self, postings, fail=None):
        self.postings = postings
        self.fail = fail
        self.queries = []

    def collect(self, query, place=None):
        self.queries.append(query)
        if self.fail:
            return [], [], {"Fake": self.fail}, []
        start = NOW.timestamp() - query.max_age_days * 86400
        found = [p for p in self.postings if jobs.title_matches(query.title, p.title) and p.created.timestamp() >= start]
        return found, ["Fake"], {}, []


def fake_deps(model=None, boards=None, web=None):
    boards = boards if boards is not None else FakeBoards([])
    return Deps(model=lambda: model, providers=lambda client: [boards], web=lambda client: web,
                now=lambda: NOW)


def dumps(value):
    return json.dumps(value)
