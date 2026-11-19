import pytest
from pydantic import ValidationError
from dreamscape.agents import evidence_problems
from dreamscape.schemas import Criteria, Evaluation
from dreamscape.tools import ToolContext, citation_check, pattern_frequencies, score
from dreamscape.runtime import inspect_message
from langchain_core.messages import AIMessage


def test_pattern_counts_once_per_entry_and_word_boundaries():
    result = pattern_frequencies([{"text": "exam exam anxiety"}, {"text": "examination"}, {"text": "EXAM", "tags": ["exam"]}], ["exam", "missing"])
    assert result["entry_count"] == 3
    assert result["patterns"][0] == {"term": "exam", "count": 2, "frequency": 2/3}
    assert result["patterns"][1]["count"] == 0
    assert pattern_frequencies([], ["exam"])["patterns"][0]["frequency"] == 0


def test_weighted_score_and_validation():
    c = dict(dream_consistency=1, personal_consistency=.5, source_support=0, assumption_avoidance=1)
    assert score(c) == 55
    with pytest.raises(ValidationError):
        score({**c, "source_support": 2})
    with pytest.raises(ValueError):
        score(c, {"bad": 1})


def test_citations_actual_results_only():
    assert citation_check(["S1", "S2"], [{"source_id": "S1"}]) == {"valid": ["S1"], "invalid": ["S2"]}
    assert citation_check(["S1"], [])["invalid"] == ["S1"]


def test_database_parameterization_and_user_scoping(setup_session, input_state):
    _, _, db, _ = setup_session()
    entry = db.add("alice", "dream", "exam", tags=["study"])
    db.add("bob", "dream", "exam secret")
    assert len(db.search("alice", "dream", "exam")) == 1
    assert db.search("' OR 1=1--", "dream", "exam") == []
    db.delete("bob", entry)
    assert db.list("alice", "dream")
    db.delete("alice", entry)
    assert db.list("alice", "dream") == []


def test_permission_cannot_be_overridden_by_tool_args(setup_session, input_state):
    _, _, db, kb = setup_session()
    db.add("alice", "dream", "exam")
    ctx = ToolContext(input_state, db, kb)
    tools = ctx.investigator()
    assert "error" in tools[0].invoke({"query": "exam"})
    assert "error" in tools[2].invoke({"terms": ["exam"]})
    assert all("user_id" not in t.args and "permission" not in t.args for t in tools)
    sets = [set(t.name for t in ts) for ts in (ctx.investigator(), ctx.researcher(), ctx.evaluator())]
    assert len(set.union(*sets)) == 7 and not sets[0] & sets[1]


def test_structured_output_rejects_invalid_decisions():
    with pytest.raises(ValidationError):
        Evaluation(next_action="UNSAFE", reason="bad")
    with pytest.raises(ValidationError):
        Evaluation(next_action="ASK_USER", reason="missing question")
    with pytest.raises(ValidationError):
        Evaluation(next_action="FINISH", reason="missing explanation")


def test_message_logging_redacts_keys(monkeypatch):
    key = "AIza" + "X" * 32
    monkeypatch.setenv("GOOGLE_API_KEY", key)
    row = inspect_message("test", AIMessage(content=key))
    assert row["class"] == "AIMessage" and key not in str(row)


def test_evidence_gate_requires_exact_passage(setup_session, input_state):
    session, *_ = setup_session()
    from dreamscape.state import DreamState
    state = DreamState.model_validate(session.start(input_state).values)
    state.evaluation.hypothesis_evaluations[0].citation_evidence[0].supporting_passage = "Invented quotation"
    assert any("absent" in p for p in evidence_problems(state.evaluation, state.research, state.retrieved_sources))
