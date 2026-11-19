from uuid import uuid4
import pytest
from dreamscape.schemas import Evaluation
from dreamscape.state import DreamState
from dreamscape.workflow import route


def test_straightforward_three_agents(setup_session, input_state):
    session, provider, _, kb = setup_session()
    snapshot = session.start(input_state)
    state = DreamState.model_validate(snapshot.values)
    assert state.execution_status == "finished"
    assert "examination next week" in state.final_explanation
    assert state.model_calls == 5
    assert set(e["agent"] for e in state.agent_trace if e["event"] == "partial_update") == {"Investigator", "Researcher", "Evaluator"}
    assert kb.queries and state.retrieved_sources[0].source_id == "S1"
    assert isinstance(state.evaluation, Evaluation)


def test_personal_context_sensitivity(setup_session, input_state):
    outputs = []
    for context in ["I have an examination next week", "I am worried about a job interview"]:
        session, *_ = setup_session()
        outputs.append(session.start(input_state.model_copy(update={"daily_life_context": context})).values["final_explanation"])
    assert "job interview" in outputs[1] and "job interview" not in outputs[0]
    assert outputs[0] != outputs[1]


def test_clarification_interrupt_checkpoint_resume(setup_session, input_state):
    session, provider, *_ = setup_session("clarification")
    paused = session.start(input_state.model_copy(update={"daily_life_context": ""}))
    assert paused.next == ("clarification",)
    assert any(task.interrupts for task in paused.tasks)
    before = DreamState.model_validate(paused.values)
    count = len(provider.inputs)
    resumed = session.resume(input_state.session_id, "I am starting a new job tomorrow")
    after = DreamState.model_validate(resumed.values)
    assert after.dream_text == before.dream_text
    assert after.clarification_count == 1 and after.clarification_answers == ["I am starting a new job tomorrow"]
    assert "new job tomorrow" in after.final_explanation
    new_inputs = provider.inputs[count:]
    investigation_call = next(c for c in new_inputs if c["schema"].__name__ == "Investigation")
    assert investigation_call["payload"]["feedback_to_agent1"] == "Clarify recent concerns"
    assert len(list(session.graph.get_state_history(session.config(input_state.session_id)))) > 6
    assert sum(c["schema"].__name__ == "Question" for c in provider.inputs if c["phase"] == "structured") == 1


def test_research_feedback_changes_hypothesis(setup_session, input_state):
    session, provider, *_ = setup_session("revision")
    state = DreamState.model_validate(session.start(input_state).values)
    assert state.research_revision_count == 1
    assert state.research.changes and state.execution_status == "finished"
    assert any(c["payload"].get("feedback_to_agent2") == "Remove unsupported certainty in H1" for c in provider.inputs)
    assert any(r.get("before") and r.get("after") for r in state.revisions)


@pytest.mark.parametrize("mode,field", [("always_revise", "research_revision_count"), ("always_ask", "clarification_count")])
def test_retry_limits_terminate(setup_session, input_state, mode, field):
    session, *_ = setup_session(mode)
    snap = session.start(input_state)
    if snap.next:
        snap = session.resume(input_state.session_id, "I prefer not to add more context")
    assert snap.values[field] == 1
    assert snap.values["execution_status"] == "finished"
    assert "limit was reached" in snap.values["final_explanation"]


@pytest.mark.parametrize("mode,expected", [("quota", "quota"), ("timeout", "timed out"), ("malformed", "Invalid structured"), ("missing_tool", "Required provider")])
def test_controlled_errors_no_retry(setup_session, input_state, mode, expected):
    session, provider, *_ = setup_session(mode)
    result = session.start(input_state).values
    assert result["execution_status"] == "error" and expected in result["error"]
    if mode in ("quota", "timeout", "malformed"):
        assert len(provider.inputs) == 1


def test_invalid_citation_triggers_real_graph_revision(setup_session, input_state):
    session, *_ = setup_session("invalid_citation")
    result = session.start(input_state).values
    assert result["research_revision_count"] == 1
    assert any("FAKE-ID" in str(r.get("feedback", "")) for r in result["revisions"])
    assert result["execution_status"] == "finished"


def test_no_relevant_source_no_invented_citation(setup_session, input_state):
    session, *_ = setup_session(empty=True)
    state = DreamState.model_validate(session.start(input_state).values)
    assert state.retrieved_sources == []
    assert not state.research.hypotheses[0].source_ids
    assert state.research.hypotheses[0].evidence_type == "speculative"
    assert not state.evaluation.supporting_source_ids


def test_request_budget(setup_session, input_state):
    session, *_ = setup_session(max_requests=3)
    result = session.start(input_state).values
    assert result["model_calls"] == 3
    assert result["execution_status"] == "error" and "request limit" in result["error"]


def test_iteration_limit(setup_session, input_state):
    session, *_ = setup_session("always_revise", max_iterations=3)
    result = session.start(input_state).values
    assert result["iteration_count"] == 3 and result["execution_status"] == "finished"


def test_session_isolation_and_stale_ids(setup_session, input_state):
    session, *_ = setup_session()
    with pytest.raises(ValueError, match="Unknown"):
        session.resume("unknown", "reply")
    with pytest.raises(ValueError, match="Incorrect"):
        session.start(input_state.model_copy(update={"user_id": "bob"}))
    session.start(input_state)
    with pytest.raises(ValueError, match="reused"):
        session.start(input_state)
    with pytest.raises(ValueError, match="not awaiting"):
        session.resume(input_state.session_id, "reply")
    other, *_ = setup_session()
    assert not other.graph.get_state(other.config(input_state.session_id)).values


def test_tool_request_toolmessage_and_following_ai(setup_session, input_state):
    session, *_ = setup_session()
    result = session.start(input_state).values
    messages = result["messages"]
    classes = {type(m).__name__ for m in messages}
    assert {"HumanMessage", "AIMessage", "SystemMessage", "ToolMessage"} <= classes
    for i, message in enumerate(messages):
        if getattr(message, "tool_calls", []):
            for call in message.tool_calls:
                assert any(getattr(m, "tool_call_id", None) == call["id"] for m in messages[i+1:])
    logs = result["agent_trace"]
    assert any(e.get("kind") == "tool_request" for e in logs)
    assert any(e.get("class") == "ToolMessage" for e in logs)
    assert any(e.get("event") == "structured_output" and e["validated"] for e in logs)


def test_permission_uses_distinct_tools(setup_session, input_state):
    session, _, journals, _ = setup_session()
    journals.add("alice", "dream", "exam exam anxious")
    journals.add("alice", "daily", "upcoming exam")
    journals.add("bob", "dream", "private exam secret")
    result = session.start(input_state.model_copy(update={"journal_access_allowed": True})).values
    assert result["recurring_patterns"]["entry_count"] == 1
    assert "private exam secret" not in str(result["journal_matches"])
    assert result["model_calls"] == 6


def test_graph_visualization_includes_both_feedback_loops(setup_session):
    session, *_ = setup_session()
    edges = {(e.source, e.target) for e in session.graph.get_graph().edges}
    assert {("evaluator", "researcher"), ("evaluator", "question"), ("clarification", "investigator"),
            ("researcher", "evaluator"), ("investigator", "researcher")} <= edges
