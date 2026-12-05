"""The presentation must follow real execution, including feedback and interruptions."""
from dreamscape.activity import AgentActivity


def test_node_starts_are_visible_before_provider_calls(setup_session, input_state):
    session, provider, *_ = setup_session()
    activity = AgentActivity()
    seen = []
    invoke = provider.invoke

    def observed_invoke(messages):
        assert activity.active in {"Investigator", "Researcher", "Evaluator"}
        assert activity.statuses[activity.active] == "Working"
        return invoke(messages)

    provider.invoke = observed_invoke

    def progress(update):
        seen.append(update)
        activity.record(update)

    snapshot = session.start(input_state, progress)
    assert snapshot.values["execution_status"] == "finished"
    assert [event["__node_start__"] for event in seen if "__node_start__" in event] == [
        "investigator", "researcher", "evaluator", "finish"]
    assert activity.outcome == "Complete" and activity.active is None
    assert set(activity.statuses.values()) == {"Complete"}
    assert [(event["sender"], event["recipient"]) for event in activity.handoffs] == [
        ("Investigator", "Researcher"), ("Researcher", "Evaluator"), ("Evaluator", "You")]
    assert activity.outputs["research_queries"]
    assert activity.outputs["research"]["hypotheses"][0]["hypothesis_id"] == "H1"
    assert {tool["name"] for tool in activity.tools} == {"retrieve_dream_research", "validate_citations"}
    assert all(tool["status"] == "Complete" for tool in activity.tools)
    assert any("__activity__" in event for event in seen)


def test_revision_handoff_contains_actual_feedback(setup_session, input_state):
    session, *_ = setup_session("revision")
    activity = AgentActivity()
    snapshot = session.start(input_state, activity.record)
    feedback = [event for event in activity.handoffs if event["kind"] == "feedback"]
    assert len(feedback) == 1 and feedback[0]["recipient"] == "Researcher"
    assert feedback[0]["detail"] == "Remove unsupported certainty in H1"
    assert activity.outputs["research"]["changes"] == snapshot.values["research"].changes
    assert len([event for event in activity.handoffs if event["sender"] == "Researcher"]) == 2


def test_clarification_handoffs_pause_and_resume_same_activity(setup_session, input_state):
    session, *_ = setup_session("clarification")
    activity = AgentActivity()
    paused = session.start(input_state, activity.record)
    assert activity.outcome == "Waiting for your reply" and activity.active is None
    assert activity.handoffs[-1]["detail"] == paused.values["follow_up_question"]
    assert activity.handoffs[-1]["recipient"] == "You"
    before = len(activity.handoffs)
    session.resume(input_state.session_id, "I start a new job tomorrow", activity.record)
    resumed = activity.handoffs[before]
    assert (resumed["sender"], resumed["recipient"]) == ("You", "Investigator")
    assert resumed["detail"] == "I start a new job tomorrow"
    assert activity.outcome == "Complete"


def test_error_does_not_show_successful_handoff(setup_session, input_state):
    session, *_ = setup_session("quota")
    activity = AgentActivity()
    session.start(input_state, activity.record)
    assert activity.outcome == "Stopped"
    assert activity.statuses == {"Investigator": "Stopped"}
    assert not activity.handoffs


def test_budget_limit_is_labeled_instead_of_approved_result(setup_session, input_state):
    session, *_ = setup_session("always_revise", max_revisions=0)
    activity = AgentActivity()
    session.start(input_state, activity.record)
    assert activity.handoffs[-1]["kind"] == "limit"
    assert activity.handoffs[-1]["summary"] == "Analysis limit reached"
