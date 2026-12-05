"""Behavioral regressions for evidence, budgets and diverse semantic retrieval."""
import json
import pytest
from dreamscape.agents import evidence_problems
from dreamscape.rag import diverse_results, read_corpus
from dreamscape.schemas import Source
from dreamscape.state import DreamState


def source(source_id, distance=.2):
    return Source(source_id=source_id, title="Synthetic test source", author="Fixture", url="https://example.invalid/test",
                  category="scientific", section="fixture", chunk_id=source_id + ":0", text="Synthetic evidence", distance=distance)


def test_diversity_prevents_one_document_crowding_out_other_sources():
    candidates = [source("A", .1), source("A", .11), source("B", .15), source("C", .25)]
    results = diverse_results(candidates, [[1, 0], [1, 0], [.8, .6], [0, 1]], 3)
    assert {s.source_id for s in results} == {"A", "B", "C"}
    assert results[0].source_id == "A"


def test_corpus_requires_attribution_and_unique_ids(tmp_path):
    from dreamscape.rag import CORPUS
    corpus = read_corpus(CORPUS)
    assert sum(s["category"] == "scientific" for s in corpus) >= 7
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps([corpus[0], corpus[0]]), encoding="utf-8")
    with pytest.raises(ValueError, match="unique"):
        read_corpus(path)


def test_revision_stops_before_it_exceeds_remaining_api_budget(setup_session, input_state):
    session, provider, *_ = setup_session("always_revise", max_requests=8)
    state = DreamState.model_validate(session.start(input_state).values)
    assert state.execution_status == "finished" and not state.error
    assert state.model_calls == len(provider.inputs) == 5
    assert "limit was reached" in state.final_explanation
    assert any(event.get("request_budget_stop") for event in state.agent_trace)


def test_evidence_is_shown_beside_its_real_retrieved_id(setup_session, input_state):
    session, *_ = setup_session()
    state = DreamState.model_validate(session.start(input_state).values)
    assert "What the evidence supports" in state.final_explanation
    assert "S1" in state.final_explanation
    assert "reflect waking concerns" in state.final_explanation


def test_evidence_cannot_be_borrowed_from_another_hypothesis(setup_session, input_state):
    session, *_ = setup_session()
    state = DreamState.model_validate(session.start(input_state).values)
    state.research.hypotheses[0].source_ids = []
    issues = evidence_problems(state.evaluation, state.research, state.retrieved_sources)
    assert any("does not belong" in issue for issue in issues)


def test_revision_history_records_actual_changed_ids(setup_session, input_state):
    session, *_ = setup_session("revision")
    state = DreamState.model_validate(session.start(input_state).values)
    revisions = [item for item in state.revisions if "changed_hypotheses" in item]
    assert revisions[0]["changed_hypotheses"] == ["H1"]


def test_displayed_journal_counts_come_from_python_not_model_text(setup_session, input_state):
    session, _, journals, _ = setup_session()
    journals.add("alice", "dream", "exam exam exam")
    journals.add("alice", "dream", "exam")
    journals.add("alice", "dream", "a quiet park")
    state = DreamState.model_validate(session.start(input_state.model_copy(update={"journal_access_allowed": True})).values)
    assert 'appears in 2 of 3 saved dream entries' in state.final_explanation


@pytest.mark.rag
@pytest.mark.skipif(__import__("os").getenv("RUN_RAG_TESTS") != "1", reason="Explicit real embedding test opt-in")
def test_real_retrieval_topics_filters_freshness_and_cache(tmp_path):
    from dreamscape.config import Settings
    from dreamscape.rag import KnowledgeBase, query_vector
    corpus = read_corpus()
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps(corpus), encoding="utf-8")
    kb = KnowledgeBase(Settings(data_dir=tmp_path), corpus_path=path)
    kb.build()
    assert kb.status()["ready"]
    queries = [
        ("recurring dreams of failure and exclusion and frustrating daily experiences", "WEINSTEIN2018"),
        ("virtual navigation maze learning during a nap and later memory performance", "WAMSLEY2010"),
        ("mundane daily events and remote autobiographical memory sources in dreams", "VALLAT2017"),
    ]
    for query, expected in queries:
        results = kb.retrieve(query)
        assert expected in {s.source_id for s in results}
        assert len({s.source_id for s in results}) == len(results)
    historical = kb.retrieve("wish fulfillment and latent dream thoughts", category="historical")
    assert historical and all(s.category == "historical" for s in historical)
    query = queries[0][0]
    hits = query_vector.cache_info().hits
    kb.retrieve(query)
    assert query_vector.cache_info().hits > hits
    # Removing a source must invalidate retrieval and remove its old vectors on rebuild.
    path.write_text(json.dumps(corpus[:-1]), encoding="utf-8")
    assert kb.status()["outdated"]
    with pytest.raises(ValueError, match="outdated"):
        kb.retrieve(query)
    kb.build()
    assert kb.status()["ready"]
    assert not kb.collection.get(where={"source_id": corpus[-1]["source_id"]})["ids"]
    print({"semantic_cases": len(queries), "source_filter": "historical", "index_freshness": "verified"})
