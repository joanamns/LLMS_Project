"""Measure fixture behavior, explicitly NOT model quality. Run from repository root."""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dreamscape.agents import Agents
from dreamscape.config import Settings
from dreamscape.database import Journals
from dreamscape.state import DreamState
from dreamscape.workflow import InvestigationSession
from tests.fakes import FakeKB, FakeProvider

results = []
with tempfile.TemporaryDirectory() as folder:
    for mode, expected in [("normal", "FINISH"), ("clarification", "ASK_USER"), ("revision", "RESEARCH_AGAIN")]:
        db = Journals(Path(folder) / (mode + ".sqlite3"))
        session = InvestigationSession(Agents(Settings(data_dir=Path(folder)), db, FakeKB(), FakeProvider(mode)), "fixture")
        initial = DreamState(session_id=mode, user_id="fixture", dream_text="I was late to an exam",
                             daily_life_context="" if mode == "clarification" else "I have an exam tomorrow")
        started = perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            snapshot = session.start(initial)
            first_route = next(e["effective_action"] for e in snapshot.values["agent_trace"] if e["event"] == "route")
            if snapshot.next:
                snapshot = session.resume(mode, "I have an exam tomorrow")
        state = DreamState.model_validate(snapshot.values)
        results.append({"fixture": mode, "expected_initial_route": expected, "observed_initial_route": first_route,
                        "route_correct": first_route == expected, "provider_attempts": state.model_calls,
                        "tool_calls": state.tool_calls, "successful_tools": state.tool_successes,
                        "elapsed_seconds": round(perf_counter() - started, 4), "status": state.execution_status,
                        "citation_ids_valid": all(s == "S1" for s in state.evaluation.supporting_source_ids)})
print(json.dumps({"warning": "Fake-provider mechanics only; not Gemini routing accuracy or scientific validity", "cases": results}, indent=2))
