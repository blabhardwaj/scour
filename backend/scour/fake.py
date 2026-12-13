from datetime import datetime, timedelta, timezone
from hashlib import sha1
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessage

from scour.agent.graph import Deps
from scour.analysis.brief import BriefText, Mentions, SkillBatch
from scour.analysis.skills import found_in
from scour.sources import JobPage, JobPosting, PayRange

COMPANIES = ["Northwind Labs", "Bluefin Systems", "Cedar Analytics", "Harbor Health", "Kestrel Pay", "Lumen Retail",
             "Meridian Logistics", "Orbit Media", "Pinecone Foods", "Quarry Energy", "Redwood Finance", "Summit Travel",
             "Tidal Software", "Union Insurance", "Vertex Mobility", "Willow Education"]
SKILLS = ["SQL", "Python", "Excel", "Power BI", "Tableau", "AWS", "Java", "Kubernetes", "React", "Figma",
          "Salesforce", "Spark", "Docker", "TypeScript", "Go", "Snowflake"]
SITES = ["LinkedIn", "Naukri", "Indeed", "Glassdoor", "Company site"]
BOARDS = ["Ashby", "Greenhouse", "Lever"]
BROAD_ROLES = {"engineer", "manager", "analyst", "developer", "designer", "consultant", "specialist"}


def usage(messages, answer):
    prompt = sum(len(str(text)) for _, text in messages) // 4
    return SimpleNamespace(usage_metadata={"input_tokens": prompt, "output_tokens": len(str(answer)) // 4 + 1})


def tokens(messages, answer):
    prompt = sum(len(str(message)) for message in messages) // 4
    out = len(str(answer)) // 4 + 1
    return {"input_tokens": prompt, "output_tokens": out, "total_tokens": prompt + out}


def seed(*parts):
    return int(sha1("|".join(map(str, parts)).encode()).hexdigest(), 16)


def fake_posting(source, title, place, index, now):
    number = seed(source, title.casefold(), place.label, index)
    skills = [SKILLS[(number >> shift) % len(SKILLS)] for shift in (0, 7, 14)]
    pay = None
    if number % 5 < 2:
        low = (6 + number % 18) * 100000 if place.country == "in" else (70 + number % 90) * 1000
        pay = PayRange(currency="INR" if place.country == "in" else "USD", interval="1 YEAR",
                       minimum=low, maximum=low * 1.4)
    web = source == "Google Jobs"
    return JobPosting(
        id=f"fake:{source.lower().replace(' ', '-')}:{number % 10**10}", title=title, location=place.label,
        company=COMPANIES[number % len(COMPANIES)], snippet=f"Fake ad for offline mode. Needs {', '.join(skills)}.",
        created=now - timedelta(days=number % 40, hours=number % 24), url=f"https://example.com/fake/{number % 10**10}",
        pay=pay, source=source, via=SITES[number % len(SITES)] if web else None)


class FakeBoardSource:
    def __init__(self, name, now=None):
        self.name = name
        self.now = now or (lambda: datetime.now(timezone.utc))

    def collect(self, query, place=None):
        count = 4 if any(word in query.title.casefold() for word in ("engineer", "developer", "data")) else 1
        start = self.now() - timedelta(days=query.max_age_days)
        found = [fake_posting(self.name, query.title, place, index, self.now()) for index in range(count)]
        return [posting for posting in found if posting.created >= start], [f"{self.name} (offline)"], {}, []


class FakeWebSource:
    name = "Google Jobs"

    def __init__(self, now=None):
        self.now = now or (lambda: datetime.now(timezone.utc))

    def search(self, query, place, page_token=None, now=None):
        page = int(page_token or 1)
        now = now or self.now()
        postings = [fake_posting(self.name, query.title, place, (page - 1) * 10 + index, now) for index in range(10)]
        return JobPage(query=query, postings=postings, boards_checked=[self.name],
                       next_page=str(page + 1) if page < 3 else None)


class ScriptedModel:
    def __init__(self):
        self.prompts = []

    def with_structured_output(self, schema, **config):
        model = self

        class Runner:
            def invoke(self, messages):
                model.prompts.append((schema.__name__, messages))
                parsed = model.answer(schema, json.loads(messages[-1][1]))
                if config.get("include_raw"):
                    return {"raw": usage(messages, parsed), "parsed": parsed, "parsing_error": None}
                return parsed

        return Runner()

    def bind_tools(self, tools, **config):
        model, names = self, {tool.name for tool in tools}

        class Runner:
            def invoke(self, messages):
                model.prompts.append(("tools", messages))
                if any(isinstance(message, AIMessage) for message in messages):
                    return AIMessage(content="", usage_metadata=tokens(messages, ""))
                data = json.loads(next(text for role, text in (m for m in messages if isinstance(m, tuple))
                                       if role == "human"))
                calls = model.calls(names, data)
                return AIMessage(content="", tool_calls=calls, usage_metadata=tokens(messages, calls))

        return Runner()

    def answer(self, schema, data):
        name = schema.__name__
        if name == "Clarity":
            role = data["role"].strip().casefold()
            asked = "role" in data["already_answered"]
            question = "" if asked or role not in BROAD_ROLES else f"Which kind of {data['role'].strip()} do you need?"
            return schema(role_question=question, location_question="")
        if name == "PlanDraft":
            return schema(title_variants=[f"Senior {data['role']}"], use_web_search=True,
                          rationale="Offline mode: search the title and its senior variant on every fake source.")
        if name == "Broadening":
            return schema(action="widen_window", new_titles=[], window_days=min(90, data["window_days"] * 2),
                          reason="Offline mode: more days add older fake ads.")
        if name == "SkillBatch":
            return SkillBatch(postings=[Mentions(posting_id=item["posting_id"], skills=found_in(item["excerpt"]))
                                        for item in data])
        if name == "BriefText":
            return BriefText(summary="This brief was made in offline mode from fake ads. Treat every figure as a demo.",
                             outlook_reason="The outlook follows the computed counts from the fake ads.")
        raise ValueError(f"No scripted answer for {name}.")

    def calls(self, names, data):
        done = {(call["tool"], call["title"].casefold(), call["page"]) for call in data["previous_calls"]
                if not call["error"]}
        calls = []
        for title in data["approved_titles"]:
            if ("search_company_boards", title.casefold(), 1) not in done:
                calls.append({"name": "search_company_boards",
                              "args": {"title": title, "max_age_days": data["plan_window_days"]}})
        if "search_web_jobs" in names and data["web_calls_left"] > 0:
            title = data["approved_titles"][0]
            page = 1 + max([page for tool, name, page in done if tool == "search_web_jobs" and name == title.casefold()],
                           default=0)
            if page <= 3 and data["relevant_postings_so_far"] < data["target_postings"]:
                calls.append({"name": "search_web_jobs", "args": {"title": title, "page": page}})
        return [{"name": call["name"], "args": call["args"], "id": f"call_{index}"}
                for index, call in enumerate(calls[:4])]


def offline_deps():
    model = ScriptedModel()
    return Deps(model=lambda: model, providers=lambda client: [FakeBoardSource(name) for name in BOARDS],
                web=lambda client: FakeWebSource())
