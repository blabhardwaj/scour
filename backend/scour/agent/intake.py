from typing import Literal

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from scour.places import PLACES, normalise
from scour.trace.recorder import recorder_of

BROAD_ROLES = {"engineer", "developer", "analyst", "manager", "consultant", "associate", "specialist",
               "designer", "any", "unsure"}
VAGUE_PLACES = {"anywhere", "any", "unsure"}


class Request(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    role: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=120)
    place_id: str | None = Field(default=None, max_length=12)
    seniority: Literal["entry", "mid", "senior", "lead"] | None = None
    work_mode: Literal["onsite", "hybrid", "remote"] | None = None
    currency: Literal["INR", "USD"] | None = None

    @model_validator(mode="after")
    def validate_place(self):
        if self.place_id is not None:
            place = PLACES.get(self.place_id)
            if place is None or normalise(self.location) != normalise(place.label):
                raise ValueError("Choose a location from the suggestions.")
        return self


def rule_questions(request, history):
    answered = {key for round_answers in history for key in round_answers}
    questions = {}
    if request.role.casefold() in BROAD_ROLES:
        questions["role"] = "Which specialisation? For example, civil engineer."
    if request.location.casefold() in VAGUE_PLACES:
        questions["location"] = "Which city or region should the search cover?"
    elif "location" not in answered and request.place_id and PLACES[request.place_id].kind == "region":
        questions["location"] = "Search the whole region, or choose one city?"
    elif questions and not request.place_id and not request.location.casefold().startswith("all of "):
        questions["location"] = "Confirm the location or narrow it to a city."
    return questions


def clarify(state, config: RunnableConfig):
    replies = interrupt(state["questions"])
    values = {k: replies[k] for k in state["questions"]}
    recorder_of(config).step("clarify.answered", "Answered: " + "; ".join(f"{k} {v}" for k, v in values.items()),
                             actor="user", input=values)
    data = {**state["request"].model_dump(), **values}
    if "location" in values:
        data["place_id"] = replies.get("place_id")
    updated = Request.model_validate(data)
    prior_answers = state.get("history", [])
    prior_questions = state.get("question_history", [])
    missing_rounds = len(prior_answers) - len(prior_questions)
    return {
        "request": updated,
        "history": [*prior_answers, values],
        "question_history": [*prior_questions, *({} for _ in range(missing_rounds)), state["questions"]],
    }
