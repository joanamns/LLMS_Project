"""A reflection must add a grounded explanation, with bounded repair and no invented fallback."""
import pytest

from dreamscape.reflection import reflection_problems
from dreamscape.schemas import FinalInterpretation
from dreamscape.state import DreamState


def quality(state):
    return next(event for event in reversed(state.agent_trace) if event.get("event") == "reflection_quality")


def test_good_explanation_needs_no_extra_request(setup_session, input_state):
    session, provider, *_ = setup_session()
    state = DreamState.model_validate(session.start(input_state).values)
    assert state.model_calls == len(provider.inputs) == 5
    assert not reflection_problems(state.evaluation.interpretation, state)
    assert not quality(state)["rewrite_attempted"]
    assert not quality(state)["fallback_used"]
    assert "readiness" in state.final_explanation


@pytest.mark.parametrize("mode,problem", [("echo", "retells"), ("source_copy", "copies a retrieved"),
                                        ("invented_anchor", "do not invent")])
def test_bad_reflection_is_rewritten_once_by_evaluator(setup_session, input_state, mode, problem):
    session, provider, *_ = setup_session(mode)
    state = DreamState.model_validate(session.start(input_state).values)
    review = quality(state)
    assert state.execution_status == "finished" and not state.error
    assert any(problem in issue for issue in review["initial_issues"])
    assert review["rewrite_attempted"] and not review["remaining_issues"] and not review["fallback_used"]
    repairs = [call for call in provider.inputs if call["schema"] is FinalInterpretation]
    assert len(repairs) == 1 and state.model_calls == 6
    assert repairs[0]["payload"]["quality_issues"] == review["initial_issues"]
    assert repairs[0]["payload"]["dream"] == input_state.dream_text
    assert state.research_revision_count == 0  # Wording repair must not rerun research.


def test_failed_rewrite_leaves_meaning_open_and_never_loops(setup_session, input_state):
    session, provider, *_ = setup_session("always_echo")
    updates = []
    state = DreamState.model_validate(session.start(input_state, updates.append).values)
    assert state.model_calls == len(provider.inputs) == 6
    assert state.execution_status == "finished" and not state.error
    assert quality(state)["remaining_issues"] and quality(state)["fallback_used"]
    assert state.evaluation.interpretation.reading_status == "insufficient_support"
    assert "meaning of your dream remains open" in state.final_explanation
    assert "Not being able to find" not in state.final_explanation
    activity_kinds = [event["__activity__"]["kind"] for event in updates if "__activity__" in event]
    assert activity_kinds.count("reflection_rewrite") == 1


def test_no_budget_for_rewrite_does_not_exceed_limit(setup_session, input_state):
    session, provider, *_ = setup_session("echo", max_requests=5)
    state = DreamState.model_validate(session.start(input_state).values)
    assert state.model_calls == len(provider.inputs) == 5
    assert not quality(state)["rewrite_attempted"] and quality(state)["fallback_used"]
    assert not state.error and state.execution_status == "finished"


def test_a_plausible_personal_fact_is_not_a_valid_anchor(setup_session, input_state):
    session, *_ = setup_session()
    state = DreamState.model_validate(session.start(input_state).values)
    draft = state.evaluation.interpretation.model_copy(update={"personal_anchor": "I am worried about an upcoming exam"})
    assert any("absent" in issue for issue in reflection_problems(draft, state))


def test_repair_receives_actual_clarification_and_only_authorized_journals(setup_session, input_state):
    session, provider, journals, _ = setup_session("echo")
    journals.add("alice", "daily", "PRIVATE OTHER JOURNAL CONTENT")
    state = input_state.model_copy(update={"clarification_answers": ["I start a new job tomorrow"],
                                          "journal_matches": {"daily": [{"text": "MUST NOT SEND WITHOUT PERMISSION"}]}})
    final = DreamState.model_validate(session.start(state).values)
    payload = next(call["payload"] for call in provider.inputs if call["schema"] is FinalInterpretation)
    assert payload["clarification_answers"] == ["I start a new job tomorrow"]
    assert "I start a new job tomorrow" in payload["supplied_personal_context"]
    assert "PRIVATE" not in str(payload) and "MUST NOT SEND" not in str(payload)
    assert final.evaluation.interpretation.reading_status == "tentative"


def test_missing_context_can_leave_meaning_open_without_forced_insight(setup_session, input_state):
    session, *_ = setup_session()
    state = DreamState.model_validate(session.start(input_state).values)
    draft = state.evaluation.interpretation.model_copy(update={
        "reading_status": "insufficient_support", "personal_anchor": None,
        "best_supported": "I cannot choose a useful personal meaning from this dream alone.",
        "why_this_fits": "The personal association with the dream's obstacle remains unknown."})
    assert not reflection_problems(draft, state)


def test_exact_dream_quote_alone_is_not_an_explanation(setup_session, input_state):
    session, *_ = setup_session()
    state = DreamState.model_validate(session.start(input_state).values)
    draft = state.evaluation.interpretation.model_copy(update={"why_this_fits": input_state.dream_text})
    assert any("without explaining" in issue for issue in reflection_problems(draft, state))


def test_insufficient_status_cannot_hide_a_copied_answer(setup_session, input_state):
    session, *_ = setup_session()
    state = DreamState.model_validate(session.start(input_state).values)
    draft = state.evaluation.interpretation.model_copy(update={
        "reading_status": "insufficient_support", "best_supported": input_state.dream_text})
    assert any("retells" in issue for issue in reflection_problems(draft, state))
