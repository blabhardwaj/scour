from datetime import timedelta
import re
from uuid import NAMESPACE_URL, uuid4, uuid5

from scour.sources import FATES, tokens, title_matches
from scour.sources.base import DESCRIPTION_LIMIT
from scour.analysis.titles import group_key

SENIORITY_WORDS = {"lead": {"lead", "principal", "staff", "head"}, "senior": {"senior", "sr", "iii"},
                   "entry": {"junior", "jr", "intern", "graduate", "trainee", "entry", "fresher"}}
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?\+?\s*(?:years?|yrs?)\b[^.]{0,40}?experience"
                   r"|experience[^.]{0,20}?(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I)
TITLE_MODES = (("remote", "remote"), ("hybrid", "hybrid"), ("on-site", "onsite"), ("onsite", "onsite"),
               ("in office", "onsite"), ("in-office", "onsite"))
TEXT_MODES = ((r"\b(?:not|no|non)[- ](?:an? )?(?:fully )?remote\b", "onsite"),
              (r"\bhybrid (?:role|work|model|schedule|position)\b", "hybrid"),
              (r"\b(?:fully|100%) remote\b|\bremote[- ](?:first|role|position|friendly)\b|\bwork from home\b",
               "remote"),
              (r"\b(?:fully )?on-?site\b|\bin[- ]office\b|\bwork from (?:the )?office\b", "onsite"))
MODE_WORDS = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}
DROPPED_LIMIT = 500
STAGES = (("found", None), ("right title", ("unparseable", "title_mismatch")), ("right place", ("location_mismatch",)),
          ("in window", ("too_old",)), ("matches preferences", ("seniority_mismatch", "work_mode_mismatch")),
          ("unique", ("duplicate",)))


def years_level(text):
    found = YEARS.search(text or "")
    if not found:
        return None, None
    years = int(found.group(1) or found.group(2))
    return ("entry" if years < 2 else "mid" if years < 5 else "senior" if years < 10 else "lead"), years


def seniority_of(title, text=None):
    words = tokens(title)
    level = next((level for level, markers in SENIORITY_WORDS.items() if words & markers), None)
    return level or years_level(text)[0]


def work_mode_of(posting):
    if posting.work_mode:
        return posting.work_mode
    heading = " ".join(part for part in (posting.title, posting.location) if part).casefold()
    if found := next((mode for marker, mode in TITLE_MODES if marker in heading), None):
        return found
    text = (posting.snippet or "")[:DESCRIPTION_LIMIT]
    return next((mode for pattern, mode in TEXT_MODES if re.search(pattern, text, re.I)), None)


def unknown_preferences(postings, request):
    counts = {}
    if request.seniority:
        counts["seniority"] = sum(seniority_of(posting.title, posting.snippet) is None for posting in postings)
    if request.work_mode:
        counts["work_mode"] = sum(work_mode_of(posting) is None for posting in postings)
    return counts


def seniority_reason(posting, level, wanted):
    if next((name for name, markers in SENIORITY_WORDS.items() if tokens(posting.title) & markers), None):
        return f"Title says {level}; scout asks for {wanted}"
    return f"Asks for {years_level(posting.snippet)[1]}+ years ({level}); scout asks for {wanted}"


def judge(posting, plan, request, now):
    if posting.created < now - timedelta(days=plan.window_days):
        return "too_old", f"Posted {(now - posting.created).days} days ago; window {plan.window_days}"
    if not any(title_matches(title, posting.title) for title in plan.titles):
        return "title_mismatch", f"Title '{posting.title}' matches none of {', '.join(plan.titles)}"
    level = seniority_of(posting.title, posting.snippet)
    if request.seniority and level and level != request.seniority:
        return "seniority_mismatch", seniority_reason(posting, level, request.seniority)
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
            "seniority": seniority_of(posting.title, posting.snippet), "fate": fate, "fate_reason": reason,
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
