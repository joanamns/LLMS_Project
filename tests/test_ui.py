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
    checkbox(app, "I understand").check()
    if access:
        checkbox(app, "Allow").check()
    if save:
        checkbox(app, "Save").check()
    click(app, "Start investigation")


def workspace(app, name):
    app.radio(key="workspace").set_value(name).run()
    assert not app.exception


def chat_text(app):
    return [text.value for text in app.text]


def final_markdown(app):
    return next(text.value for text in app.markdown if text.value.startswith("### Dream summary"))


def test_startup_missing_api_key_allows_intake_but_never_starts(launch):
    app, provider, _, kb = launch(key=False)
    assert any("GOOGLE_API_KEY" in item.value for item in app.warning)
    assert conversation(app).session is None
    speak(app, "hi")
    assert any("at least 5" in item.value for item in app.error)
    speak(app, "   ")
    assert conversation(app).phase == Phase.COLLECT_DREAM
    intake(app)
    start(app)
    assert conversation(app).phase == Phase.READY_TO_ANALYZE
    assert conversation(app).thread_id is None and not provider.inputs and not kb.queries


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
    click(app, "Start investigation")
    assert "Acknowledge the data notice" in app.error[0].value
    assert not provider.inputs and not kb.queries
    assert conversation(app).session is None and conversation(app).thread_id is None


def test_optional_declines_and_exact_dreamstate_construction(launch):
    app, provider, db, _ = launch()
    speak(app, "I don't remember")
    assert conversation(app).phase == Phase.COLLECT_DREAM
    speak(app, f"  {DREAM}  ")
    for reply in ("I don't remember.", "I’m not sure", "I'd rather not share!"):
        speak(app, reply)
    checkbox(app, "I understand").check().run()
    assert not provider.inputs  # Acknowledgement alone does not execute the graph.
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
    assert all(label in markdown for label in ("Main themes", "Possible waking-life connections",
                                               "Best-supported interpretation", "Alternative interpretations", "Uncertainty"))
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
    assert not current.inputs and not current.acknowledged and len(current.history) == 1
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
    assert not current.journal_access_allowed and not current.save_to_journal and not current.acknowledged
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
    assert not db.list("student-local", "dream")
    attempts = len(provider.inputs)
    app.run()
    assert len(provider.inputs) == attempts
