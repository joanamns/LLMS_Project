"""Construct the real installed Gemini adapter; no network invocation or credential claim."""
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
