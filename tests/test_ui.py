"""Exercise native Streamlit widgets with explicit, offline provider and RAG fixtures."""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dreamscape import agents, rag
from dreamscape.conversation import ChatMessage, Phase, RunProgress
from dreamscape.database import Journals
from dreamscape.schemas import Evaluation, Question
from dreamscape.state import DreamState
from .fakes import FakeKB, FakeProvider


APP = Path(__file__).resolve().parents[1] / "app.py"
DREAM = "I arrived late for an exam and could not find my pen."
CONTEXT = "I have several exams next week."
KEY = "offline-ui-test-key"


@pytest.fixture
def launch(monkeypatch, tmp_path):
    real_agents = agents.Agents

    def launch_app(mode="normal", *, key=True, empty=False, provider=None, kb=None):
        provider = provider or FakeProvider(mode)
        kb = kb or FakeKB(empty)
        monkeypatch.setenv("DREAMSCAPE_DATA_DIR", str(tmp_path))
        # An empty env var also prevents a developer's local .env from supplying a key.
        monkeypatch.setenv("GOOGLE_API_KEY", KEY if key else "")
        monkeypatch.setattr(rag, "KnowledgeBase", lambda settings: kb)
        monkeypatch.setattr(agents, "Agents", lambda settings, journals, kb: real_agents(settings, journals, kb, provider))
        app = AppTest.from_file(str(APP), default_timeout=30).run()
        assert not app.exception
        return app, provider, Journals(tmp_path / "journals.sqlite3"), kb

    return launch_app


def conversation(app):
    return app.session_state["conversation"]


def speak(app, text):
    app.chat_input[0].set_value(text).run()
    assert not app.exception


def intake(app, daily=CONTEXT):
    for reply in (DREAM, "Anxiety and embarrassment.", daily, "Stressed and overwhelmed."):
        speak(app, reply)


def click(app, label):
    next(widget for widget in app.button if widget.label == label).click().run()
    assert not app.exception


def checkbox(app, prefix):
    return next(widget for widget in app.checkbox if widget.label.startswith(prefix))


def start(app, *, access=False, save=False):
    if access:
        checkbox(app, "Allow").check()
    if save:
        checkbox(app, "Save").check()
    click(app, "Start investigation")


def workspace(app, name):
    click(app, "Back to dream" if name == "Conversation" else name)


def chat_text(app):
    return [text.value for text in app.text]


def final_markdown(app):
    # Inspect the rendered result across its cards and sections, without relying on one Markdown element.
    required_sections = {"### What your dream may be expressing", "### Dream summary", "### Uncertainty and limitations"}
    results = ["\n\n".join(text.value for text in message.markdown) for message in app.chat_message]
    results = [text for text in results if required_sections.issubset(text.splitlines())]
    assert len(results) == 1, f"Expected one complete final interpretation, found {len(results)}"
    return results[0]


def test_startup_missing_api_key_allows_intake_but_never_starts(launch):
    app, provider, _, kb = launch(key=False)
    assert any("GOOGLE_API_KEY" in item.value for item in app.warning)
    assert conversation(app).session is None
    speak(app, "hi")
    assert any("at least 5" in item.value for item in app.error)
    speak(app, "   ")
    assert conversation(app).phase == Phase.COLLECT_DREAM
    intake(app)
    assert next(widget for widget in app.button if widget.label == "Start investigation").disabled
    app.run()
    assert conversation(app).phase == Phase.READY_TO_ANALYZE
    assert conversation(app).thread_id is None and not provider.inputs and not kb.queries
    workspace(app, "Developer logs")
    local, = [json.loads(item.value) for item in app.json if "local_diagnostic" in item.value]
    assert local["error_category"] == "missing_api_key" and local["provider_status"] == "not_invoked"
    assert not app.table


def test_sequential_intake_validates_limits_and_collects_without_provider(launch):
    app, provider, _, kb = launch()
    assert "Tell me about a dream" in chat_text(app)[0]
    assert len(app.chat_message) == 1
    phases = (Phase.COLLECT_DREAM, Phase.COLLECT_EMOTIONS, Phase.COLLECT_DAILY_CONTEXT, Phase.COLLECT_MOOD)
    prompts = ("What emotions", "Is anything happening", "How have you been feeling", "Your dream is ready")
    limits = (8000, 300, 5000, 200)
    for phase, limit, reply, question in zip(phases, limits, (DREAM, "Sadness", CONTEXT, "Stressed"), prompts):
        assert conversation(app).phase == phase
        assert app.chat_input[0].proto.max_chars == limit
        speak(app, reply)
        assert chat_text(app)[-2] == reply
        assert question in chat_text(app)[-1]
        app.run()
        assert chat_text(app).count(reply) == 1 and not provider.inputs and not kb.queries
    assert len(app.chat_message) == 9
    assert not any(widget.value for widget in app.checkbox)
    assert not any("I understand" in widget.label for widget in app.checkbox)
    click(app, "Start investigation")
    assert conversation(app).phase == Phase.FINISHED
    assert len(provider.inputs) == 5 and kb.queries


def test_optional_declines_and_exact_dreamstate_construction(launch):
    app, provider, db, _ = launch()
    speak(app, "I don't remember")
    assert conversation(app).phase == Phase.COLLECT_DREAM
    speak(app, f"  {DREAM}  ")
    for reply in ("I don't remember.", "I’m not sure", "I'd rather not share!"):
        speak(app, reply)
    assert not provider.inputs  # Intake never executes the graph automatically.
    click(app, "Start investigation")
    state = DreamState.model_validate(conversation(app).snapshot().values)
    assert state.user_id == "student-local" and state.session_id == conversation(app).thread_id
    assert state.dream_text == DREAM
    assert state.dream_emotions == state.daily_life_context == state.reported_mood == ""
    assert state.journal_access_allowed is False and not db.list(state.user_id, "dream")
    assert state.execution_status == "finished" and len(provider.inputs) == 5


def test_final_citations_consent_and_journal_saving_are_not_duplicated(launch):
    kb = FakeKB()
    retrieve = kb.retrieve

    def retrieve_with_unreviewed_source(query):
        sources = retrieve(query)
        extra = sources[0].model_copy(update={"source_id": "UNREVIEWED", "chunk_id": "UNREVIEWED:0"})
        return [*sources, extra]

    kb.retrieve = retrieve_with_unreviewed_source
    app, provider, db, _ = launch(kb=kb)
    intake(app)
    start(app, access=True, save=True)
    current = conversation(app)
    assert current.phase == Phase.FINISHED and current.session.owned_threads == {current.thread_id}
    state = DreamState.model_validate(current.snapshot().values)
    assert (state.dream_emotions, state.daily_life_context, state.reported_mood) == (
        "Anxiety and embarrassment.", CONTEXT, "Stressed and overwhelmed.")
    assert state.journal_access_allowed and state.model_calls == len(provider.inputs) == 6
    assert not state.journal_matches["dream"]  # Saving occurs after the full graph run.
    assert {event["agent"] for event in state.agent_trace if event["event"] == "partial_update"} == {
        "Investigator", "Researcher", "Evaluator"}
    assert {source.source_id for source in state.retrieved_sources} == {"S1", "UNREVIEWED"}
    markdown = final_markdown(app)
    assert all(label in markdown for label in ("Main themes", "Connection to your waking life",
                                               "What your dream may be expressing", "Another possible perspective", "Uncertainty"))
    assert "Recurring journal patterns" not in markdown
    links = [item.proto for item in app.get("link_button")]
    assert len(links) == 1 and links[0].label.startswith("S1 · Synthetic test source")
    assert links[0].url == "https://example.invalid/synthetic"
    assert not app.json and not app.chat_input
    count = len(app.chat_message)
    app.run().run()
    assert len(app.chat_message) == count and len(provider.inputs) == 6
    assert [r["text"] for r in db.list(state.user_id, "dream")] == [DREAM]
    assert [r["text"] for r in db.list(state.user_id, "daily")] == [CONTEXT]


@pytest.mark.parametrize("reply", ["I start a new job tomorrow", "skip"])
def test_real_graph_pause_resumes_owned_thread_and_preserves_transcript(launch, reply):
    app, provider, db, _ = launch("clarification")
    intake(app, daily="skip")
    start(app, save=True)
    current = conversation(app)
    thread = current.thread_id
    paused = current.snapshot()
    assert current.phase == Phase.AWAITING_CLARIFICATION
    assert paused.next == ("clarification",) and any(task.interrupts for task in paused.tasks)
    question = paused.values["follow_up_question"]
    assert question in chat_text(app)
    assert not db.list(current.profile, "dream")
    attempts = len(provider.inputs)
    app.run().run()
    assert chat_text(app).count(question) == 1 and len(provider.inputs) == attempts
    speak(app, "   ")
    assert conversation(app).phase == Phase.AWAITING_CLARIFICATION and len(provider.inputs) == attempts
    speak(app, reply)
    assert conversation(app).thread_id == thread and current.session.owned_threads == {thread}
    state = DreamState.model_validate(current.snapshot().values)
    answer = reply if reply != "skip" else "I prefer not to provide additional information."
    assert state.clarification_count == 1 and state.clarification_answers == [answer]
    assert state.execution_status == "finished" and answer.rstrip(".") in final_markdown(app)
    assert chat_text(app).count(question) == 1
    assert sum(c["schema"] is Question and c["phase"] == "structured" for c in provider.inputs) == 1
    assert "Waiting for clarification" in [item.label for item in current.history if isinstance(item, RunProgress)]
    assert "Investigation completed" in [item.label for item in current.history if isinstance(item, RunProgress)]
    app.run()
    assert [row["text"] for row in db.list(current.profile, "dream")] == [DREAM]
    assert not db.list(current.profile, "daily")


def test_research_revision_and_developer_logs(launch):
    app, provider, _, _ = launch("revision")
    # The tester's artificial key exercises redaction of both raw and formatted values.
    speak(app, f"{DREAM} {KEY}")
    for reply in ("Stressed", CONTEXT, "skip"):
        speak(app, reply)
    start(app)
    state = DreamState.model_validate(conversation(app).snapshot().values)
    assert state.research_revision_count == 1 and state.execution_status == "finished"
    assert len(provider.inputs) == state.model_calls == 9
    assert any("Revising research hypotheses" in item.value for item in app.markdown)
    assert KEY not in final_markdown(app) and KEY not in " ".join(chat_text(app))
    assert not app.json and not app.code
    workspace(app, "Developer logs")
    assert any("Gemini attempts: 9" in item.value for item in app.caption)
    assert any("ToolMessage" in item.label for item in app.expander)
    assert any("Actual retrieved passages" in item.label for item in app.expander)
    assert any("__start__" in item.value for item in app.code)
    assert len(app.selectbox[0].options) > 6
    app.selectbox[0].select_index(1).run()
    assert not app.exception
    events = [json.loads(item.value) for item in app.json]
    assert KEY not in str(events)
    attempts = [e for e in events if e.get("event") == "request_diagnostic"]
    assert len(attempts) == len(provider.inputs) == 9
    assert all(e["token_usage"] == "Unavailable" for e in attempts)
    assert any(item.value == "Gemini request diagnostics" for item in app.subheader)
    assert len(app.table) == 1 and len(app.table[0].value) == 9
    app.run()
    assert sum(json.loads(item.value).get("event") == "request_diagnostic" for item in app.json) == 9
    assert len(provider.inputs) == 9
    assert any(event.get("effective_action") == "RESEARCH_AGAIN" for event in events)
    tool_results = {event["tool_call_id"] for event in events if event.get("class") == "ToolMessage"}
    tool_calls = {call["id"] for event in events if event.get("class") == "AIMessage" for call in event["tool_calls"]}
    assert tool_calls and tool_calls == tool_results
    workspace(app, "Conversation")
    assert "Dream summary" in final_markdown(app) and len(provider.inputs) == 9


def test_no_evidence_and_reflection_do_not_start_another_run(launch):
    provider = FakeProvider()
    invoke = provider.invoke

    def add_reflection(messages):
        result = invoke(messages)
        if provider.phase == "structured" and provider.schema is Evaluation:
            result["parsed"].interpretation.reflective_question = "What would help you feel prepared?"
        return result

    provider.invoke = add_reflection
    app, _, _, _ = launch(provider=provider, empty=True)
    intake(app)
    start(app)
    assert "no research sources that adequately supported" in final_markdown(app)
    assert "What would help you feel prepared?" in final_markdown(app)
    assert not app.get("link_button") and not app.chat_input
    app.run()
    assert len(provider.inputs) == 5


@pytest.mark.parametrize("access,shows_patterns", [(False, False), (True, True)])
def test_only_authorized_recurring_journal_patterns_are_shown(launch, access, shows_patterns):
    provider = FakeProvider()
    invoke = provider.invoke

    def add_pattern(messages):
        result = invoke(messages)
        if provider.phase == "structured" and provider.schema is Evaluation:
            result["parsed"].interpretation.journal_patterns = ["Exams appeared in two journal entries."]
        return result

    provider.invoke = add_pattern
    app, _, db, _ = launch(provider=provider)
    db.add("student-local", "dream", "My first exam dream")
    db.add("student-local", "dream", "A second exam dream")
    intake(app)
    start(app, access=access)
    assert ("Recurring journal patterns" in final_markdown(app)) is shows_patterns


def test_journal_add_view_delete_and_new_dream(launch):
    app, provider, db, _ = launch()
    workspace(app, "Journals")
    app.text_area[0].set_value("Fictional exam dream")
    click(app, "Save entry")
    assert "Saved locally." in app.success[0].value
    assert "Fictional exam dream" in chat_text(app)
    workspace(app, "Conversation")
    intake(app)
    start(app)
    click(app, "New dream")
    current = conversation(app)
    assert current.phase == Phase.COLLECT_DREAM and current.session is None and current.thread_id is None
    assert not current.inputs and len(current.history) == 1
    assert not current.activity.handoffs and not current.activity.outputs
    assert len(provider.inputs) == 5 and db.list(current.profile, "dream")
    workspace(app, "Journals")
    click(app, "Delete entry")
    assert not db.list(current.profile, "dream")


def test_profile_switch_clears_paused_conversation_and_old_checkpoints(launch):
    app, provider, db, _ = launch("clarification")
    db.add("student-local", "dream", "private first profile exam dream")
    db.add("different-profile", "dream", "second profile exam dream")
    intake(app, daily="skip")
    start(app, access=True, save=True)
    previous = conversation(app)
    assert previous.phase == Phase.AWAITING_CLARIFICATION
    assert "second profile" not in str(previous.snapshot().values["journal_matches"])
    attempts = len(provider.inputs)
    next(widget for widget in app.text_input if widget.label == "Local journal profile").set_value("different-profile").run()
    current = conversation(app)
    assert current.phase == Phase.COLLECT_DREAM and current.profile == "different-profile"
    assert current.session is None and current.thread_id is None and len(chat_text(app)) == 1
    assert not current.journal_access_allowed and not current.save_to_journal
    assert not current.activity.handoffs and not current.activity.outputs
    workspace(app, "Journals")
    assert "second profile exam dream" in chat_text(app)
    assert not any("first profile" in item for item in chat_text(app))
    workspace(app, "Developer logs")
    assert not app.json and not app.code
    assert len(provider.inputs) == attempts and len(db.list("student-local", "dream")) == 1


@pytest.mark.parametrize("error,expected", [
    (RuntimeError("429 RESOURCE_EXHAUSTED"), "quota/rate limit"),
    (RuntimeError("403 API_KEY_INVALID"), "credentials"),
    (RuntimeError("404 MODEL_NOT_FOUND"), "model is unavailable"),
    (TimeoutError("timed out"), "timed out"),
])
def test_api_error_preserves_conversation_and_never_retries(launch, error, expected):
    provider = FakeProvider()
    attempts = []

    def fail(messages):
        attempts.append(messages)
        raise error

    provider.invoke = fail
    app, _, db, _ = launch(provider=provider)
    intake(app)
    start(app, save=True)
    assert conversation(app).phase == Phase.ERROR
    assert expected in app.error[0].value and DREAM in chat_text(app)
    assert not db.list("student-local", "dream")
    app.run().run()
    assert len(attempts) == 1 and len(app.error) == 1
    assert not any(item.kind == "result" for item in conversation(app).history if isinstance(item, ChatMessage))
    workspace(app, "Developer logs")
    failure, = [json.loads(item.value) for item in app.json if "request_diagnostic" in item.value]
    assert failure["provider_status"] == "failed" and failure["agent"] == "Investigator"
    assert failure["schema"] == "Investigation" and len(attempts) == 1


def test_stale_clarification_never_starts_a_thread(launch):
    app, provider, _, _ = launch("clarification")
    intake(app, daily="skip")
    start(app)
    current = conversation(app)
    attempts = len(provider.inputs)
    current.session.owned_threads.clear()
    speak(app, "My first day at a new job is tomorrow.")
    assert current.phase == Phase.ERROR and "missing or stale" in app.error[0].value
    assert len(provider.inputs) == attempts and not current.session.owned_threads


def test_retrieval_failure_gives_index_rebuild_guidance(launch):
    kb = FakeKB()

    def unavailable(query):
        raise OSError("index unavailable")

    kb.retrieve = unavailable
    app, provider, db, _ = launch(kb=kb)
    intake(app)
    start(app, save=True)
    assert conversation(app).phase == Phase.ERROR
    assert "python -m dreamscape.cli index --rebuild" in app.error[0].value
    assert not app.get("doc_string")
    trace = conversation(app).snapshot().values["agent_trace"]
    assert any(event.get("error_category") == "research_index" and event["provider_status"] == "not_invoked"
               for event in trace if event["event"] == "local_diagnostic")
    assert not db.list("student-local", "dream")
    attempts = len(provider.inputs)
    app.run()
    assert len(provider.inputs) == attempts


def test_details_can_be_edited_before_any_llm_call(launch):
    app, provider, _, _ = launch()
    intake(app)
    next(field for field in app.text_area if field.label == "Waking-life context").set_value("I am preparing for an important interview.")
    click(app, "Update details")
    assert not provider.inputs
    start(app)
    state = DreamState.model_validate(conversation(app).snapshot().values)
    assert state.daily_life_context == "I am preparing for an important interview."
    assert "interview" in state.final_explanation


def test_manual_reexploration_uses_new_thread_and_explicit_start(launch):
    app, provider, _, _ = launch("clarification")
    intake(app, daily="skip")
    start(app)
    speak(app, "I start a new job tomorrow")
    old_thread = conversation(app).thread_id
    old_attempts = len(provider.inputs)
    click(app, "Add context and re-explore")
    assert conversation(app).phase == Phase.READY_TO_ANALYZE
    assert conversation(app).session is None and not conversation(app).activity.handoffs
    assert conversation(app).inputs["dream_text"] == DREAM
    assert len(provider.inputs) == old_attempts
    start(app)
    current = conversation(app)
    state = DreamState.model_validate(current.snapshot().values)
    assert current.thread_id != old_thread and state.execution_status == "finished"
    assert state.clarification_answers == ["I start a new job tomorrow"]
    assert len(provider.inputs) == old_attempts + 5


def test_error_retry_is_explicit_and_does_not_lose_dream(launch):
    app, provider, _, _ = launch("quota")
    intake(app)
    start(app)
    assert conversation(app).phase == Phase.ERROR
    click(app, "Try this dream again")
    assert conversation(app).inputs["dream_text"] == DREAM
    assert conversation(app).phase == Phase.READY_TO_ANALYZE
    assert len(provider.inputs) == 1
    app.run()
    assert len(provider.inputs) == 1


def test_research_library_shows_categories_without_gemini(launch):
    app, provider, _, _ = launch()
    workspace(app, "Research library")
    assert not provider.inputs and not app.exception
    assert any("Curated sources" in metric.label for metric in app.metric)
    assert any("FREUD1913" in item.label for item in app.expander)
    app.selectbox[0].select("Scientific research").run()
    assert not app.exception
    assert not any("FREUD1913" in item.label for item in app.expander)
    assert any("WAMSLEY2010" in item.label for item in app.expander)


def test_clarification_accepts_natural_declines(launch):
    app, provider, _, _ = launch("clarification")
    intake(app, daily="skip")
    start(app)
    speak(app, "I'd rather not share")
    state = DreamState.model_validate(conversation(app).snapshot().values)
    assert state.clarification_answers == ["I prefer not to provide additional information."]
    assert state.execution_status == "finished"


def test_agent_workspace_exposes_actual_outputs_and_no_gemini_gate(launch):
    app, provider, _, _ = launch("revision")
    intake(app)
    assert [widget.label for widget in app.checkbox] == ["Allow journal search", "Save to my journals"]
    assert not app.get("link_button")
    start(app)
    activity = conversation(app).activity
    assert {tab.label for tab in app.tabs} == {"Investigator", "Researcher", "Evaluator", "Handoffs"}
    assert activity.outputs["model_calls"] == len(provider.inputs) == 9
    assert any("Actual search queries" in item.value for item in app.caption)
    assert any("Remove unsupported certainty in H1" in str(item.value) for item in app.get("html"))
    assert not app.json


def test_helmak_has_no_sidebar_or_intake_navigation(launch):
    app, provider, _, _ = launch()
    assert not app.sidebar.children and not app.radio
    html = " ".join(str(item.value) for item in app.get("html"))
    assert "HELMAK" in html and "DreamScape" not in html
    assert 'aria-label="Exploration progress"' not in html
    assert not provider.inputs


def test_agent_findings_are_visible_without_opening_tabs(launch):
    app, provider, _, _ = launch("revision")
    intake(app)
    start(app)
    html = " ".join(str(item.value) for item in app.get("html"))
    for detail in ("Your reported feelings", "Anxiety and embarrassment.", "Search query",
                   "Possible reading", "Remove unsupported certainty in H1", "Agent communication"):
        assert detail in html
    evaluator_payloads = [call["payload"] for call in provider.inputs if call["schema"] is Evaluation and call["phase"] == "structured"]
    assert evaluator_payloads[-1]["dream_emotions"] == "Anxiety and embarrassment."
    assert evaluator_payloads[-1]["reported_mood"] == "Stressed and overwhelmed."


@pytest.mark.parametrize("mode,expected", [("echo", "Rewritten once"), ("always_echo", "Meaning left open")])
def test_reflection_quality_outcome_is_visible_and_not_retried_on_rerun(launch, mode, expected):
    app, provider, _, _ = launch(mode)
    intake(app)
    start(app)
    html = " ".join(str(item.value) for item in app.get("html"))
    assert expected in html
    assert len(provider.inputs) == 6
    assert "readiness" in final_markdown(app) if mode == "echo" else "meaning of your dream remains open" in final_markdown(app)
    app.run()
    assert len(provider.inputs) == 6


def test_expanded_reflection_view_matches_download_without_another_request(launch, monkeypatch):
    import streamlit as st
    from .test_interpretation_contract import fixture

    case, evaluation = fixture("academic", with_sources=True)
    unicode_text = "Élan — البيت 🌓"
    evaluation.interpretation.reflection_title += " · " + unicode_text
    provider = FakeProvider()
    invoke = provider.invoke
    download_button = st.download_button
    downloads = []

    def expanded(messages):
        result = invoke(messages)
        if provider.phase == "structured" and provider.schema is Evaluation:
            result["parsed"].interpretation = evaluation.interpretation.model_copy(deep=True)
        return result

    def capture(label, data, *args, **kwargs):
        if label == "Keep this reflection":
            downloads.append(data)
        return download_button(label, data, *args, **kwargs)

    provider.invoke = expanded
    monkeypatch.setattr(st, "download_button", capture)
    app, _, _, _ = launch(provider=provider)
    for reply in (case.dream_text, case.dream_emotions, case.daily_life_context, "skip"):
        speak(app, reply)
    start(app)
    visible = final_markdown(app)
    exported = downloads[-1]
    assert conversation(app).phase == Phase.FINISHED and len(provider.inputs) == 5
    for excerpt in ("Searching for a way forward", "Understanding your dream elements", "Phone stops working",
                    "Your emotional landscape", "Connection to your waking life", case.daily_life_context.rstrip("."),
                    "What the evidence supports", "The overlapping deadlines", "A moment for reflection"):
        assert excerpt in visible and excerpt in exported
    assert "Another possible perspective" not in visible and "Another possible perspective" not in exported
    assert "https://example.invalid/synthetic" in exported and "request_diagnostic" not in exported
    assert unicode_text in visible and unicode_text in exported.encode("utf-8").decode("utf-8")
    assert len(app.get("link_button")) == 1 and not app.json
    app.run()
    assert downloads[-1] == exported and len(provider.inputs) == 5
