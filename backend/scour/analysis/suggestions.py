from typing import Any, Literal

from pydantic import BaseModel

from scour.analysis.titles import group_key

MAX_WINDOW = 90
FEW_ADS = 15
RARE_PAY_PERCENT = 10
PREFERENCE_FATES = {"seniority": "seniority_mismatch", "work_mode": "work_mode_mismatch"}


SuggestionKey = Literal["add_title_variant", "widen_window", "enable_web_search", "drop_preference",
                        "pay_rarely_disclosed"]


class Suggestion(BaseModel):
    key: SuggestionKey
    text: str
    action: dict[str, Any] | None


def suggest(brief, plan, request, fates, web_available):
    found = []
    kept = brief.matched_postings
    planned = {group_key(title) for title in plan.titles}
    if len(brief.title_groups) > 1:
        second = brief.title_groups[1]
        if second.count >= 2 and group_key(second.label) not in planned:
            found.append(Suggestion(
                key="add_title_variant", action={"titles": [*plan.titles, second.label][:6]},
                text=f"Add '{second.label}' as a title: {second.count} kept ads use it."))
    if kept < plan.minimum and plan.window_days < MAX_WINDOW:
        window = min(MAX_WINDOW, plan.window_days * 2)
        found.append(Suggestion(key="widen_window", action={"window_days": window},
                                text=f"Widen the window from {plan.window_days} to {window} days to find more ads."))
    if not plan.web_search and kept < FEW_ADS and web_available:
        found.append(Suggestion(key="enable_web_search", action={"web_search": True},
                                text="Turn on web search (Google Jobs) to add LinkedIn, Naukri and Indeed listings."))
    for preference, fate in PREFERENCE_FATES.items():
        removed = fates.get(fate, 0)
        if getattr(request, preference) and removed > kept:
            found.append(Suggestion(
                key="drop_preference", action={"drop_preference": preference},
                text=f"Drop the {preference.replace('_', ' ')} preference: it removed {removed} ads, more than the "
                     f"{kept} kept."))
    if kept and 100 * brief.pay_reported / kept < RARE_PAY_PERCENT:
        found.append(Suggestion(key="pay_rarely_disclosed", action=None,
                                text="Pay is rarely disclosed here, so expect to set pay without a market band."))
    return found
