from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import interrupt, Command
from .state import DreamState


def route(state: DreamState):
    return "FINISH" if state.error else state.next_action


def clarification(state: DreamState):
    if state.error:
        return {}
    # No LLM call or persistence before interrupt: this node re-executes on resume.
    answer = interrupt({"question": state.follow_up_question, "session_id": state.session_id})
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 3000:
        return {"error": "Clarification must contain 1-3000 characters.", "execution_status": "error"}
    return {"clarification_answers": [answer.strip()], "clarification_count": state.clarification_count + 1,
            "execution_status": "running", "agent_trace": [{"event": "clarification_resumed", "session_id": state.session_id}]}


def finish(state: DreamState):
    return {"execution_status": "error" if state.error else "finished",
            "agent_trace": [{"event": "finished", "error": state.error, "model_calls": state.model_calls}]}


def build_graph(agents):
    builder = StateGraph(DreamState)
    builder.add_node("investigator", agents.investigator)
    builder.add_node("researcher", agents.researcher)
    builder.add_node("evaluator", agents.evaluator)
    builder.add_node("question", agents.question)
    builder.add_node("clarification", clarification)
    builder.add_node("finish", finish)
    builder.add_edge(START, "investigator")
    builder.add_conditional_edges("investigator", lambda s: "finish" if s.error else "researcher",
                                  {"finish": "finish", "researcher": "researcher"})
    builder.add_conditional_edges("researcher", lambda s: "finish" if s.error else "evaluator",
                                  {"finish": "finish", "evaluator": "evaluator"})
    builder.add_conditional_edges("evaluator", route,
                                  {"FINISH": "finish", "ASK_USER": "question", "RESEARCH_AGAIN": "researcher"})
    builder.add_conditional_edges("question", lambda s: "finish" if s.error else "clarification",
                                  {"finish": "finish", "clarification": "clarification"})
    builder.add_conditional_edges("clarification", lambda s: "finish" if s.error else "investigator",
                                  {"finish": "finish", "investigator": "investigator"})
    builder.add_edge("finish", END)
    serde = JsonPlusSerializer(allowed_msgpack_modules=[("dreamscape.schemas", name) for name in (
        "Investigation", "Research", "Evaluation", "Source", "DreamFeatures", "WakingFeatures", "Connection",
        "Question", "Hypothesis", "Criteria", "CitationEvidence", "Assessment", "FinalInterpretation")])
    return builder.compile(checkpointer=MemorySaver(serde=serde))


class InvestigationSession:
    """Retain one instance in Streamlit session_state; never share it globally across browsers."""
    def __init__(self, agents, user_id):
        self.graph = build_graph(agents)
        self.user_id = user_id
        self.settings = agents.settings
        self.owned_threads = set()

    def config(self, thread_id):
        return {"configurable": {"thread_id": thread_id}, "recursion_limit": self.settings.max_iterations + 12}

    def start(self, state, progress=None):
        if state.user_id != self.user_id or state.session_id in self.owned_threads:
            raise ValueError("Incorrect user or reused session identifier")
        self.owned_threads.add(state.session_id)
        return self._run(state.model_dump(), state.session_id, progress)

    def resume(self, thread_id, answer, progress=None):
        if thread_id not in self.owned_threads:
            raise ValueError("Unknown or stale session identifier")
        snapshot = self.graph.get_state(self.config(thread_id))
        if not any(t.interrupts for t in snapshot.tasks):
            raise ValueError("This investigation is not awaiting clarification")
        if not answer.strip() or len(answer) > 3000:
            raise ValueError("Clarification must contain 1-3000 characters")
        return self._run(Command(resume=answer), thread_id, progress)

    def _run(self, value, thread_id, progress):
        for mode, update in self.graph.stream(value, self.config(thread_id), stream_mode=["updates", "tasks", "custom"]):
            if not progress:
                continue
            if mode == "updates":
                progress(update)
            elif mode == "tasks" and "input" in update:
                progress({"__node_start__": update["name"]})
            elif mode == "custom" and update.get("event") == "agent_activity":
                progress({"__activity__": update})
        return self.graph.get_state(self.config(thread_id))
