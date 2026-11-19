"""Streamlit script execution tests: no Gemini calls or fabricated app output."""
from pathlib import Path
from streamlit.testing.v1 import AppTest


def test_app_startup_missing_key_and_consent_validation(monkeypatch, tmp_path):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("DREAMSCAPE_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert any("GOOGLE_API_KEY" in w.value for w in app.warning)
    app.button[0].click().run()
    assert not app.exception
    assert any("five characters" in e.value for e in app.error)


def test_app_journal_add_and_view(monkeypatch, tmp_path):
    monkeypatch.setenv("DREAMSCAPE_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
    next(x for x in app.text_area if x.label == "Journal text").set_value("Fictional exam dream")
    next(x for x in app.button if x.label == "Save entry").click().run()
    assert not app.exception
    assert any("Saved locally" in s.value for s in app.success)
    assert any("Fictional exam dream" in x.value for x in app.markdown)


def test_ui_analysis_pause_resume_with_explicit_test_provider(monkeypatch, tmp_path):
    from dreamscape.agents import Agents
    from dreamscape.config import Settings
    from dreamscape.database import Journals
    from dreamscape.workflow import InvestigationSession
    from .fakes import FakeKB, FakeProvider
    monkeypatch.setenv("DREAMSCAPE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GOOGLE_API_KEY", "offline-ui-test-key")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
    test_session = InvestigationSession(Agents(Settings(data_dir=tmp_path), Journals(tmp_path / "test.sqlite3"),
                                              FakeKB(), FakeProvider("clarification")), "student-local")
    app.session_state["session"] = test_session
    next(x for x in app.text_area if x.label == "Describe your dream").set_value("I was late to an exam")
    next(x for x in app.checkbox if x.label.startswith("I understand")).check()
    next(x for x in app.button if x.label == "Analyze dream").click().run()
    assert not app.exception
    thread = app.session_state["thread"]
    assert test_session.graph.get_state(test_session.config(thread)).next == ("clarification",)
    next(x for x in app.text_area if x.label.startswith("Your reply")).set_value("I start a new job tomorrow")
    next(x for x in app.button if x.label == "Continue this investigation").click().run()
    assert not app.exception
    assert app.session_state["thread"] == thread
    assert any("new job tomorrow" in x.value for x in app.markdown)
    assert test_session.graph.get_state(test_session.config(thread)).values["execution_status"] == "finished"
