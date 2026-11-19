import pytest
from langchain_core.messages import AIMessage
from dreamscape.runtime import AgentRuntime, ExecutionError, gemini_factory, safe_error
from dreamscape.config import Settings
from dreamscape.schemas import Question
from dreamscape.tools import ToolContext
from dreamscape.workflow import route
from .fakes import FakeProvider


def test_missing_key_is_controlled(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ExecutionError, match="GOOGLE_API_KEY"):
        gemini_factory(Settings())


@pytest.mark.parametrize("error,part", [(RuntimeError("403 API_KEY_INVALID secret"), "credentials"),
                                       (RuntimeError("429 quota secret"), "quota"),
                                       (TimeoutError("timed out secret"), "timed out")])
def test_safe_errors_do_not_echo_provider_payload(error, part):
    assert part in safe_error(error) and "secret" not in safe_error(error)


def test_tool_error_yields_matched_error_message(setup_session, input_state):
    session, provider, db, kb = setup_session()
    def fail(query):
        raise OSError("fixture failure")
    kb.retrieve = fail
    values = session.start(input_state).values
    assert values["execution_status"] == "error"
    errors = [m for m in values["messages"] if getattr(m, "status", "") == "error"]
    assert errors and errors[0].tool_call_id
    assert "Research retrieval failed" in values["error"]


def test_tool_flood_is_bounded(setup_session, input_state):
    session, _, _, kb = setup_session("tool_flood", max_tool_calls=2)
    result = session.start(input_state).values
    # Python executes at most two retrieval calls in the Researcher invocation.
    assert len(kb.queries) == 2
    errors = [m for m in result["messages"] if getattr(m, "status", "") == "error"]
    assert errors and all("budget" in m.content for m in errors)


def test_clarification_answer_validation_preserves_pause(setup_session, input_state):
    session, *_ = setup_session("clarification")
    session.start(input_state)
    with pytest.raises(ValueError, match="1-3000"):
        session.resume(input_state.session_id, "")
    assert session.graph.get_state(session.config(input_state.session_id)).next == ("clarification",)


def test_clarification_research_refresh_does_not_spend_revision(setup_session, input_state):
    session, *_ = setup_session("clarification")
    session.start(input_state)
    final = session.resume(input_state.session_id, "I start a job tomorrow").values
    assert final["research_revision_count"] == 0


def test_empty_journals_and_missing_source_details(setup_session, input_state):
    _, _, db, kb = setup_session()
    state = input_state.model_copy(update={"journal_access_allowed": True})
    ctx = ToolContext(state, db, kb)
    tools = ctx.investigator()
    assert tools[0].invoke({"query": "exam"}) == []
    assert tools[2].invoke({"terms": ["exam"]})["entry_count"] == 0


def test_unchanged_research_cannot_be_reported_as_revision(setup_session, input_state):
    import json
    from dreamscape.schemas import Research
    session, provider, *_ = setup_session("revision")
    original = provider.invoke
    def unchanged(messages):
        result = original(messages)
        payload = json.loads(messages[1].content)
        if provider.phase == "structured" and provider.schema is Research and payload.get("feedback_to_agent2"):
            result["parsed"].hypotheses = Research.model_validate(payload["previous_research"]).hypotheses
        return result
    provider.invoke = unchanged
    values = session.start(input_state).values
    assert values["execution_status"] == "error" and "unchanged hypotheses" in values["error"]
