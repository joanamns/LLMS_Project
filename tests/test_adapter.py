"""Construct the real installed Gemini adapter; no network invocation or credential claim."""
from google.genai._api_client import BaseApiClient
from google.genai.errors import ServerError
from langchain_core.messages import HumanMessage
import pytest

from dreamscape.config import Settings
from dreamscape.runtime import gemini_factory
from dreamscape.schemas import Evaluation, Investigation, Question, Research
from dreamscape.tools import ToolContext


def test_installed_gemini_adapter_binds_all_toolsets_and_native_schemas(monkeypatch, setup_session, input_state):
    monkeypatch.setenv("GOOGLE_API_KEY", "offline-construction-test-key")
    _, _, db, kb = setup_session()
    model = gemini_factory(Settings())
    ctx = ToolContext(input_state, db, kb)
    for tools in [ctx.investigator(), ctx.researcher(), ctx.evaluator()]:
        assert model.bind_tools(tools)
    for schema in [Investigation, Research, Evaluation, Question]:
        assert model.with_structured_output(schema, method="json_schema", include_raw=True)


@pytest.mark.parametrize("status", [503, 504])
@pytest.mark.parametrize("tool_call", [False, True])
def test_installed_adapter_dispatches_once_on_provider_error(monkeypatch, setup_session, input_state, status, tool_call):
    monkeypatch.setenv("GOOGLE_API_KEY", "offline-construction-test-key")
    _, _, db, kb = setup_session()
    model = gemini_factory(Settings())
    if tool_call:
        runnable = model.bind_tools(ToolContext(input_state, db, kb).researcher(), tool_choice="retrieve_dream_research")
    else:
        runnable = model.with_structured_output(Research, method="json_schema", include_raw=True)
    calls = []

    def fail(client, request, stream=False):
        calls.append(request)
        raise ServerError(code=status, response_json={"error": {"message": "Offline transport fixture"}})

    monkeypatch.setattr(BaseApiClient, "_request_once", fail)
    with pytest.raises(ServerError) as raised:
        runnable.invoke([HumanMessage(content="Synthetic offline case")])
    assert raised.value.code == status and len(calls) == 1
