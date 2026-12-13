from pydantic import BaseModel

TOP_SKILLS = 5


class PayChange(BaseModel):
    currency: str
    interval: str
    median_before: float
    median_after: float
    lower_before: float
    lower_after: float
    upper_before: float
    upper_after: float


class Changes(BaseModel):
    previous_run_id: str
    previous_number: int
    ads_before: int
    ads_after: int
    pay: PayChange | None
    pay_note: str | None
    outlook_before: str | None
    outlook_after: str | None
    skills_added: list[str]
    skills_dropped: list[str]
    skills_kept: list[str]
    notes: list[str]


def top_skills(brief):
    return [skill["label"] for skill in brief.get("skills", [])[:TOP_SKILLS]]


def pay_change(before, after, number):
    if not before and not after:
        return None, None
    if not before:
        return None, f"Run {number} had no pay band; this run has one."
    if not after:
        return None, f"This run has no pay band; run {number} had one."
    if (before["currency"], before["interval"]) != (after["currency"], after["interval"]):
        return None, f"Pay is in {after['currency']} per {after['interval']} now and was {before['currency']} per {before['interval']}, so it is not compared."
    return PayChange(currency=after["currency"], interval=after["interval"], median_before=before["median"],
                     median_after=after["median"], lower_before=before["lower"], lower_after=after["lower"],
                     upper_before=before["upper"], upper_after=after["upper"]), None


def changes(previous_run_id, previous_number, before, after):
    pay, pay_note = pay_change(before.get("pay_band"), after.get("pay_band"), previous_number)
    old, new = top_skills(before), top_skills(after)
    notes = []
    if before.get("window_days") != after.get("window_days"):
        notes.append(f"The search window changed from {before['window_days']} to {after['window_days']} days.")
    if before.get("location") != after.get("location"):
        notes.append(f"The location changed from {before['location']} to {after['location']}.")
    return Changes(previous_run_id=previous_run_id, previous_number=previous_number,
                   ads_before=before["matched_postings"], ads_after=after["matched_postings"], pay=pay,
                   pay_note=pay_note, outlook_before=before.get("hiring_outlook"),
                   outlook_after=after.get("hiring_outlook"), skills_added=[s for s in new if s not in old],
                   skills_dropped=[s for s in old if s not in new], skills_kept=[s for s in new if s in old],
                   notes=notes)
