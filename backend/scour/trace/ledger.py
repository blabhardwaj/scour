from datetime import timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

from scour.sources import FATES, tokens, title_matches
from scour.analysis.titles import group_key

SENIORITY_WORDS = {"lead": {"lead", "principal", "staff", "head"}, "senior": {"senior", "sr", "iii"},
                   "entry": {"junior", "jr", "intern", "graduate", "trainee", "entry", "fresher"}}
WORK_MODES = (("remote", "remote"), ("hybrid", "hybrid"), ("on-site", "onsite"), ("onsite", "onsite"),
              ("in office", "onsite"))
MODE_WORDS = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}
DROPPED_LIMIT = 500
STAGES = (("found", None), ("right title", ("unparseable", "title_mismatch")), ("right place", ("location_mismatch",)),
          ("in window", ("too_old",)), ("matches preferences", ("seniority_mismatch", "work_mode_mismatch")),
          ("unique", ("duplicate",)))


def seniority_of(title):
    words = tokens(title)
    return next((level for level, markers in SENIORITY_WORDS.items() if words & markers), None)


def work_mode_of(posting):
    text = " ".join(part for part in (posting.title, posting.location, (posting.snippet or "")[:600]) if part).casefold()
    return next((mode for marker, mode in WORK_MODES if marker in text), None)


def judge(posting, plan, request, now):
    if posting.created < now - timedelta(days=plan.window_days):
        return "too_old", f"Posted {(now - posting.created).days} days ago; window {plan.window_days}"
    if not any(title_matches(title, posting.title) for title in plan.titles):
        return "title_mismatch", f"Title '{posting.title}' matches none of {', '.join(plan.titles)}"
    level = seniority_of(posting.title)
    if request.seniority and level and level != request.seniority:
        return "seniority_mismatch", f"Title says {level}; scout asks for {request.seniority}"
    mode = work_mode_of(posting)
    if request.work_mode and mode and mode != request.work_mode:
        return "work_mode_mismatch", f"{MODE_WORDS[mode]}; scout asks for {MODE_WORDS[request.work_mode].lower()}"
    return "kept", None


def ledger_id(run_id, provider_id):
    return str(uuid5(NAMESPACE_URL, f"{run_id}:{provider_id}"))


def posting_row(posting, fate, reason=None, step=None, duplicate_of=None):
    return {"provider_id": posting.id, "source": posting.source, "via": posting.via, "url": posting.url,
            "title": posting.title, "title_group": group_key(posting.title), "company": posting.company,
            "location": posting.location,
            "created": posting.created.isoformat(), "date_estimated": posting.date_estimated,
            "undated": posting.undated, "snippet": posting.snippet,
            "pay": posting.pay.model_dump() if posting.pay else None, "work_mode": work_mode_of(posting),
            "seniority": seniority_of(posting.title), "fate": fate, "fate_reason": reason,
            "duplicate_of": duplicate_of, "found_by_step": step}


def dropped_row(item, step=None):
    return {"provider_id": item.url or f"{item.source}:{item.company}:{item.title}:{uuid4().hex[:8]}",
            "source": item.source, "via": None, "url": item.url, "title": item.title or "Unreadable ad",
            "company": item.company, "location": item.location,
            "created": item.created.isoformat() if item.created else None, "date_estimated": False,
            "undated": item.created is None, "snippet": None, "pay": None, "work_mode": None, "seniority": None,
            "fate": item.fate, "fate_reason": item.reason, "duplicate_of": None, "found_by_step": step}


def funnel(counts, analysed=0):
    total = sum(counts.get(fate, 0) for fate in FATES)
    stages, left = [], total
    for name, removed in STAGES:
        left -= sum(counts.get(fate, 0) for fate in removed or ())
        stages.append({"stage": name, "count": left})
    stages.append({"stage": "analysed for skills", "count": analysed})
    return stages
