from datetime import datetime, timezone
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessage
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
    def __init__(self, structured=None, tool_rounds=None, one_call_per_reply=False):
        self.structured = {name: list(value) if isinstance(value, list) else value
                           for name, value in (structured or {}).items()}
        self.tool_rounds = list(tool_rounds or [])
        self.prompts = []
        self.bound = []
        self.one_call_per_reply = one_call_per_reply
        self.tool_requests = 0

    def with_structured_output(self, schema, **config):
        assert config.get("method") == "json_schema" and config.get("strict") is True
        model = self

        class Runner:
            def invoke(self, messages):
                model.prompts.append((schema.__name__, messages))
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

    def bind_tools(self, tools, **config):
        model = self
        model.bound.append([tool.name for tool in tools])
        queue = None

        class Runner:
            def invoke(self, messages):
                nonlocal queue
                model.tool_requests += 1
                model.prompts.append(("tools", messages))
                if queue is None:
                    queue = model.tool_rounds.pop(0) if model.tool_rounds else []
                    if isinstance(queue, Exception):
                        raise queue
                    queue = list(queue)
                take = queue[:1] if model.one_call_per_reply else list(queue)
                del queue[:len(take)]
                return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{model.tool_requests}_{n}"}
                                                         for n, (name, args) in enumerate(take)],
                                 usage_metadata={**USAGE, "total_tokens": 120})

        return Runner()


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
