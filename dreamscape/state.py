import operator
from typing import Annotated, Any, Literal
from pydantic import BaseModel, ConfigDict, Field
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from .schemas import Evaluation, Investigation, Research, Source


class DreamState(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    session_id: str
    user_id: str
    dream_text: str = Field(min_length=5, max_length=8000)
    daily_life_context: str = Field(default="", max_length=5000)
    reported_mood: str = Field(default="", max_length=200)
    dream_emotions: str = Field(default="", max_length=300)
    journal_access_allowed: bool = False
    investigation: Investigation | None = None
    research: Research | None = None
    evaluation: Evaluation | None = None
    retrieved_sources: list[Source] = Field(default_factory=list)
    journal_matches: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    recurring_patterns: dict[str, Any] = Field(default_factory=dict)
    research_queries: Annotated[list[str], operator.add] = Field(default_factory=list)
    revisions: Annotated[list[dict[str, Any]], operator.add] = Field(default_factory=list)
    clarification_answers: Annotated[list[str], operator.add] = Field(default_factory=list)
    feedback_to_agent1: str | None = None
    feedback_to_agent2: str | None = None
    follow_up_question: str | None = None
    next_action: Literal["ASK_USER", "RESEARCH_AGAIN", "FINISH"] = "FINISH"
    final_explanation: str | None = None
    clarification_count: int = 0
    research_revision_count: int = 0
    iteration_count: int = 0
    model_calls: int = 0
    tool_calls: int = 0
    tool_successes: int = 0
    elapsed_seconds: float = 0
    execution_status: Literal["running", "waiting", "finished", "error"] = "running"
    error: str | None = None
    messages: Annotated[list[AnyMessage], add_messages] = Field(default_factory=list)
    agent_trace: Annotated[list[dict[str, Any]], operator.add] = Field(default_factory=list)
