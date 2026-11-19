import pytest
from dreamscape.agents import Agents
from dreamscape.config import Settings
from dreamscape.database import Journals
from dreamscape.state import DreamState
from dreamscape.workflow import InvestigationSession
from .fakes import FakeKB, FakeProvider


@pytest.fixture
def setup_session(tmp_path):
    def create(mode="normal", empty=False, **limits):
        settings = Settings(data_dir=tmp_path, **limits)
        journals = Journals(tmp_path / "journals.sqlite3")
        provider, kb = FakeProvider(mode), FakeKB(empty)
        session = InvestigationSession(Agents(settings, journals, kb, provider), "alice")
        return session, provider, journals, kb
    return create


@pytest.fixture
def input_state():
    return DreamState(session_id="test-thread", user_id="alice", dream_text="I was late for an exam and could not find the room.",
                      daily_life_context="I have an examination next week.")
