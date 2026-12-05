from datetime import datetime, timedelta
import json
from types import SimpleNamespace

from google.genai.errors import ServerError
from httpx import ConnectError, ReadTimeout
from langchain_core.messages import AIMessage
from langchain_google_genai.chat_models import GoogleAPIError
import pytest

from dreamscape import runtime
from dreamscape.config import Settings
from dreamscape.runtime import AgentRuntime
from dreamscape.schemas import Question


def records(values, event="request_diagnostic"):
    return [record for record in values["agent_trace"] if record["event"] == event]


def test_timing_schema_and_real_usage_from_raw_message(monkeypatch, input_state):
    ticks = iter([100.0, 200.0, 204.25])
    monkeypatch.setattr(runtime, "time", SimpleNamespace(perf_counter=lambda: next(ticks)))
    tracker = AgentRuntime("Investigator", input_state, Settings())
    raw = AIMessage(content="Fixture", usage_metadata={"input_tokens": 23, "output_tokens": 7, "total_tokens": 30,
                         "output_token_details": {"reasoning": 2}})
    runnable = SimpleNamespace(invoke=lambda messages: {"raw": raw, "parsed": {"question": "What is missing?"}})
    parsed = tracker.invoke(runnable, [], "structured_output", operation="clarification_question", schema=Question)
    assert isinstance(parsed, Question)
    event, = records({"agent_trace": tracker.trace})
    assert event["duration_seconds"] == 4.25 and event["timeout_seconds"] == 60
    assert event["schema"] == "Question" and event["validation_status"] == "passed"
    assert event["provider_status"] == "success" and event["http_status"] is None
    assert event["token_usage"] == {"input_tokens": 23, "output_tokens": 7, "total_tokens": 30,
                                    "output_token_details": {"reasoning": 2}}
    for key in ("started_at", "ended_at"):
        assert datetime.fromisoformat(event[key]).utcoffset() == timedelta(0)


def test_numbering_usage_and_journal_tools_preserve_counters(setup_session, input_state):
    session, provider, *_ = setup_session()
    invoke = provider.invoke

    def with_usage(messages):
        result = invoke(messages)
        if isinstance(result, AIMessage):
            result.usage_metadata = {"input_tokens": 12, "output_tokens": 3, "total_tokens": 15}
        return result

    provider.invoke = with_usage
    values = session.start(input_state.model_copy(update={"journal_access_allowed": True})).values
    attempts = records(values)
    assert len(attempts) == values["model_calls"] == len(provider.inputs) == 6
    assert [e["request_number"] for e in attempts] == list(range(1, 7))
    assert [e["remaining_requests"] for e in attempts] == list(range(15, 9, -1))
    assert {e["agent"] for e in attempts} == {"Investigator", "Researcher", "Evaluator"}
    assert [e["operation"] for e in attempts] == ["investigator_journal_tools", "investigator_analysis", "research_tools",
                                                 "research_hypotheses", "evaluator_tools", "structured_evaluation"]
    assert [e["schema"] for e in attempts] == [None, "Investigation", None, "Research", None, "Evaluation"]
    assert attempts[0]["token_usage"]["total_tokens"] == 15 and attempts[1]["token_usage"] is None
    assert attempts[-1]["checks"]["evidence"] == "passed" and values["tool_calls"] > 0


@pytest.mark.parametrize("code,category", [(503, "provider_unavailable"), (504, "provider_deadline"),
                                           (429, "rate_limit_or_quota"), (401, "authentication"),
                                           (403, "authentication"), (404, "not_found")])
def test_http_status_and_privacy(setup_session, input_state, monkeypatch, code, category):
    session, provider, *_ = setup_session()
    secret = "synthetic-secret-key"
    monkeypatch.setenv("GOOGLE_API_KEY", secret)
    session.settings.model = f"configured-{secret}-ghp_{'x' * 30}"

    def fail(messages):
        raise GoogleAPIError(code=code, response_json={"error": {"message": f"{secret} {input_state.dream_text}"}})

    provider.invoke = fail
    values = session.start(input_state).values
    event, = records(values)
    legacy, = records(values, "request_error")
    assert event["http_status"] == legacy["http_status"] == code
    assert event["error_category"] == category and event["provider_status"] == "failed"
    assert event["validation_status"] == "not_run" and values["model_calls"] == 1
    stored = json.dumps([event, legacy])
    assert all(value not in stored for value in (secret, input_state.dream_text, "ghp_", "response_json"))


@pytest.mark.parametrize("quota_id,expected", [("GenerateRequestsPerDayPerProject", "daily_quota"),
                                              ("GenerateRequestsPerMinutePerProject", "rate_limit")])
def test_quota_window_uses_structured_evidence(quota_id, expected):
    exc = ServerError(code=429, response_json={"error": {"details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]}
    ]}})
    assert runtime.error_details(exc)[1] == expected


@pytest.mark.parametrize("error,category", [(ReadTimeout("x"), "local_timeout"), (ConnectError("x"), "network")])
def test_local_transport_error_without_http_status(setup_session, input_state, error, category):
    session, provider, *_ = setup_session()

    def fail(messages):
        raise error

    provider.invoke = fail
    event, = records(session.start(input_state).values)
    assert event["error_category"] == category and event["http_status"] is None


@pytest.mark.parametrize("result,status", [({"parsed": None, "parsing_error": ValueError("bad output")}, "parsing_failed"),
                                           ({"parsed": {"question": "no"}}, "validation_failed")])
def test_provider_success_is_separate_from_structured_failure(input_state, result, status):
    tracker = AgentRuntime("Investigator", input_state, Settings())
    raw = AIMessage(content="Fixture response", response_metadata={"http_status": 200})
    runnable = SimpleNamespace(invoke=lambda messages: {**result, "raw": raw})
    with pytest.raises((ValueError, runtime.ExecutionError)):
        tracker.invoke(runnable, [], "structured_output", schema=Question)
    event, = records({"agent_trace": tracker.trace})
    assert event["provider_status"] == "success" and event["validation_status"] == status
    assert event["http_status"] == 200
    assert not records({"agent_trace": tracker.trace}, "request_error")


def test_clarification_preserves_diagnostics_and_numbers(setup_session, input_state):
    session, provider, *_ = setup_session("clarification")
    paused = session.start(input_state).values
    prior = records(paused)
    assert prior[-1]["operation"] == "clarification_question" and prior[-1]["schema"] == "Question"
    assert prior[-1]["agent"] == "Investigator"
    resumed = session.resume(input_state.session_id, "I have an exam soon").values
    attempts = records(resumed)
    assert attempts[:len(prior)] == prior
    assert [e["request_number"] for e in attempts] == list(range(1, len(provider.inputs) + 1))
    assert {e["session_id"] for e in attempts} == {input_state.session_id}


def test_deterministic_rejections_and_reflection_rewrite(setup_session, input_state):
    session, provider, *_ = setup_session("always_echo")
    attempts = records(session.start(input_state).values)
    assert len(attempts) == len(provider.inputs) == 6
    assert attempts[-2]["checks"] == {"evidence": "passed", "reflection": "rejected"}
    assert attempts[-1]["schema"] == "FinalInterpretation" and attempts[-1]["operation"] == "reflection_rewrite"
    assert attempts[-1]["agent"] == "Evaluator" and attempts[-1]["checks"] == {"reflection": "rejected"}
    assert attempts[-1]["provider_status"] == "success" and attempts[-1]["validation_status"] == "passed"


def test_evidence_rejection_is_visible_before_research_revision(setup_session, input_state):
    session, *_ = setup_session("invalid_citation")
    attempts = records(session.start(input_state).values)
    assert attempts[4]["checks"] == {"evidence": "rejected"}
    assert [e["operation"] for e in attempts[5:7]] == ["research_revision_tools", "research_revision_hypotheses"]
    assert attempts[6]["checks"] == {"research_revision": "passed"}


def test_budget_exhaustion_does_not_invoke_provider(setup_session, input_state):
    session, provider, *_ = setup_session(max_requests=3)
    values = session.start(input_state).values
    assert len(records(values)) == values["model_calls"] == len(provider.inputs) == 3
    blocked, = records(values, "local_diagnostic")
    assert blocked["operation"] == "evaluator_tools" and blocked["remaining_requests"] == 0
    assert blocked["provider_status"] == "not_invoked" and blocked["error_category"] == "request_budget"
    assert "request_number" not in blocked


def test_missing_key_is_a_local_diagnostic(monkeypatch, input_state):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    tracker = AgentRuntime("Investigator", input_state, Settings())
    with pytest.raises(runtime.ExecutionError, match="GOOGLE_API_KEY"):
        tracker.run(Question, "System", {}, operation="clarification_question")
    assert tracker.calls == 0
    event, = records({"agent_trace": tracker.trace}, "local_diagnostic")
    assert event["error_category"] == "missing_api_key" and event["provider_status"] == "not_invoked"
