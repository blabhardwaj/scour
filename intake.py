from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from locations import PLACES, normalise


class Request(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    role: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=120)
    place_id: str | None = Field(default=None, max_length=12)

    @model_validator(mode="after")
    def validate_place(self):
        if self.place_id is not None:
            place = PLACES.get(self.place_id)
            if place is None or normalise(self.location) != normalise(place.label):
                raise ValueError("Choose a location from the suggestions.")
        return self


class Intake(TypedDict, total=False):
    request: Request
    questions: dict[str, str]
    history: list[dict[str, str]]
    question_history: list[dict[str, str]]
    status: str


def assess(state: Intake):
    request = state["request"]
    questions = {}
    if request.role.casefold() in {"engineer", "developer", "analyst", "any", "unsure"}:
        questions["role"] = "Which specialisation? For example, civil engineer."
    if request.location.casefold() in {"anywhere", "any", "unsure"}:
        questions["location"] = "Which city or region should the search cover?"
    elif questions and (
        (request.place_id and PLACES[request.place_id].kind == "region")
        or (not request.place_id and not request.location.casefold().startswith("all of "))
    ):
        questions["location"] = "Confirm the location or narrow it to a city."
    status = "ready"
    if questions:
        status = "edit" if len(state.get("history", [])) >= 2 else "clarify"
    return {"questions": questions, "status": status}


def clarify(state: Intake):
    replies = interrupt(state["questions"])
    values = {k: replies[k] for k in state["questions"]}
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


def build_graph(checkpointer=None):
    graph = StateGraph(Intake)
    graph.add_node("assess", assess)
    graph.add_node("clarify", clarify)
    graph.add_edge(START, "assess")
    graph.add_conditional_edges(
        "assess", lambda state: state["status"],
        {"clarify": "clarify", "edit": END, "ready": END},
    )
    graph.add_edge("clarify", "assess")
    return graph.compile(checkpointer=checkpointer if checkpointer is not None else InMemorySaver())
