"""Opt-in only: these tests send fictional text to Gemini and consume free quota."""
import os
from uuid import uuid4
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from dreamscape.config import Settings
from dreamscape.runtime import gemini_factory, inspect_message
from dreamscape.schemas import Question

pytestmark = [pytest.mark.live, pytest.mark.skipif(os.getenv("RUN_GEMINI_SMOKE") != "1", reason="Explicit live API opt-in required")]


def test_gemini_invocation_native_schema_and_function_call():
    from langchain_core.tools import tool
    from langchain_core.messages import HumanMessage
    settings = Settings.from_env()
    model = gemini_factory(settings)
    @tool
    def add_numbers(a: int, b: int) -> int:
        """Add two integers deterministically."""
        return a + b
    messages = [HumanMessage(content="Call add_numbers with 2 and 3, then use its result.")]
    request = model.bind_tools([add_numbers], tool_choice="add_numbers").invoke(messages)
    assert isinstance(request, AIMessage) and request.tool_calls
    call = request.tool_calls[0]
    result = ToolMessage(content=str(add_numbers.invoke(call["args"])), name=call["name"], tool_call_id=call["id"])
    followup = model.with_structured_output(Question, method="json_schema", include_raw=True).invoke(
        messages + [request, result, HumanMessage(content="Return one reflective question mentioning the result of the addition.")])
    assert isinstance(followup["parsed"], Question) and followup["parsing_error"] is None
    for message in [messages[0], request, result, followup["raw"]]:
        inspect_message("Live Gemini smoke", message)
    print("Live tested model:", settings.model)


def test_live_full_workflow(tmp_path):
    from dreamscape.agents import Agents
    from dreamscape.database import Journals
    from dreamscape.rag import KnowledgeBase
    from dreamscape.state import DreamState
    from dreamscape.workflow import InvestigationSession
    settings = Settings.from_env().model_copy(update={"data_dir": tmp_path})
    kb = KnowledgeBase(settings); kb.build()
    session = InvestigationSession(Agents(settings, Journals(tmp_path / "journal.sqlite3"), kb), "live-fictional")
    state = DreamState(session_id=str(uuid4()), user_id="live-fictional", dream_text="I arrived late for an exam and could not find my room.",
                       daily_life_context="I have an examination next week and have been studying.", dream_emotions="worried")
    snapshot = session.start(state)
    if any(t.interrupts for t in snapshot.tasks):
        snapshot = session.resume(state.session_id, "I am worried I will not finish studying in time.")
    final = DreamState.model_validate(snapshot.values)
    assert not final.error and final.execution_status == "finished" and final.final_explanation
    assert final.retrieved_sources and final.evaluation
    assert any(isinstance(m, ToolMessage) for m in final.messages)
    print({"model": settings.model, "calls": final.model_calls, "seconds": final.elapsed_seconds})
