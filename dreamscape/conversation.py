"""Browser-local intake and presentation state, separate from the LangGraph state."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from threading import Lock
from typing import Literal
from uuid import uuid4

from .schemas import Source
from .state import DreamState
from .workflow import InvestigationSession


class Phase(Enum):
    COLLECT_DREAM = auto()
    COLLECT_EMOTIONS = auto()
    COLLECT_DAILY_CONTEXT = auto()
    COLLECT_MOOD = auto()
    READY_TO_ANALYZE = auto()
    ANALYZING = auto()
    AWAITING_CLARIFICATION = auto()
    FINISHED = auto()
    ERROR = auto()


INTAKE = {
    Phase.COLLECT_DREAM: ("dream_text", "Welcome to DreamScape AI. Tell me about a dream you recently had."),
    Phase.COLLECT_EMOTIONS: ("dream_emotions", "What emotions did you experience during the dream?"),
    Phase.COLLECT_DAILY_CONTEXT: ("daily_life_context", "Is anything happening in your waking life that might be relevant to this dream?"),
    Phase.COLLECT_MOOD: ("reported_mood", "How have you been feeling recently?"),
}
NEXT = dict(zip(INTAKE, [*INTAKE.keys()][1:] + [Phase.READY_TO_ANALYZE]))
INPUT_SCHEMA = DreamState.model_json_schema()["properties"]
DECLINES = {"skip", "i don't remember", "i'm not sure", "i'd rather not share", "prefer not to say", "no comment"}


def declined(text: str) -> bool:
    normalized = text.casefold().replace("’", "'").rstrip(".!? ")
    return normalized in DECLINES


@dataclass
class ChatMessage:
    role: Literal["assistant", "user"]
    text: str
    kind: Literal["text", "result", "error", "notice"] = "text"
    sources: tuple[Source, ...] = ()


@dataclass
class RunProgress:
    label: str = "Investigation in progress"
    status: Literal["running", "complete", "error"] = "running"
    events: list[str] = field(default_factory=list)

    def record(self, update):
        for node, changes in update.items():
            if node == "__interrupt__":
                self.events.append("Waiting for your clarification.")
            elif changes and not changes.get("error"):
                if node in ("investigator", "researcher", "evaluator"):
                    self.events.append({
                        "investigator": "Investigated personal context.",
                        "researcher": "Searched the research index and prepared hypotheses.",
                        "evaluator": "Evaluated possible interpretations.",
                    }[node])
                if node == "evaluator" and changes.get("next_action") == "RESEARCH_AGAIN":
                    self.events.append("Revising research hypotheses based on the evaluation.")


@dataclass
class Conversation:
    profile: str
    phase: Phase = Phase.COLLECT_DREAM
    widget_id: str = field(default_factory=lambda: str(uuid4()))
    inputs: dict[str, str] = field(default_factory=dict)
    history: list[ChatMessage | RunProgress] = field(default_factory=lambda: [
        ChatMessage("assistant", INTAKE[Phase.COLLECT_DREAM][1]),
    ])
    acknowledged: bool = False
    journal_access_allowed: bool = False
    save_to_journal: bool = False
    session: InvestigationSession | None = None
    thread_id: str | None = None
    displayed_questions: set[int] = field(default_factory=set)
    # None means the action has already been consumed or nothing is queued.
    pending: tuple[Literal["start", "resume"], str] | None = None
    run_lock: Lock = field(default_factory=Lock, repr=False)

    def collect(self, text: str) -> str | None:
        name, _ = INTAKE[self.phase]
        minimum = INPUT_SCHEMA[name].get("minLength", 1)
        maximum = INPUT_SCHEMA[name]["maxLength"]
        text = text.strip()
        if self.phase == Phase.COLLECT_DREAM and (len(text) < minimum or declined(text)):
            return f"Describe your dream in at least {minimum} characters to continue."
        if not minimum <= len(text) <= maximum:
            return f"Enter {minimum}–{maximum} characters, or type skip for an optional question."
        self.inputs[name] = "" if declined(text) else text
        self.history.append(ChatMessage("user", text))
        self.phase = NEXT[self.phase]
        question = (INTAKE[self.phase][1] if self.phase in INTAKE else
                    "Your dream is ready to explore. Review the data notice and choose your journal preferences to begin.")
        self.history.append(ChatMessage("assistant", question))
        return None

    def queue(self, action: Literal["start", "resume"], answer: str = ""):
        self.pending = (action, answer)
        self.history.append(RunProgress())
        self.phase = Phase.ANALYZING

    def snapshot(self):
        if self.session and self.thread_id in self.session.owned_threads:
            return self.session.graph.get_state(self.session.config(self.thread_id))
        return None
