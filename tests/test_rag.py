import os
import pytest
from dreamscape.config import Settings
from dreamscape.rag import KnowledgeBase, chunks


def test_chunk_overlap():
    assert list(chunks("a b c d e", size=3, overlap=1)) == ["a b c", "c d e"]


@pytest.mark.rag
@pytest.mark.skipif(os.getenv("RUN_RAG_TESTS") != "1", reason="Enable real model integration with RUN_RAG_TESTS=1")
def test_real_minilm_chroma_vectors_semantic_retrieval(tmp_path):
    kb = KnowledgeBase(Settings(data_dir=tmp_path))
    empty = tmp_path / "empty.json"
    empty.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="No source documents"):
        kb.build(empty)
    with pytest.raises(ValueError, match="index missing"):
        kb.retrieve("dreams and daily life")
    built = kb.build(rebuild=True)
    assert built["dimensions"] == 384 and built["chunks"] >= 4
    stored = kb.collection.get(include=["embeddings", "metadatas"])
    assert len(stored["embeddings"][0]) == 384
    assert any(abs(float(x)) > .001 for x in stored["embeddings"][0])
    results = kb.retrieve("everyday experiences and emotions carried into dreams")
    assert any(s.source_id == "FOGLI2020" for s in results)
    assert all(s.url and s.chunk_id and s.author and s.text for s in results)
    assert kb.details("FOGLI2020")["category"] == "scientific"
    strict = KnowledgeBase(Settings(data_dir=tmp_path, max_distance=0))
    assert strict.retrieve("an unrelated query about spacecraft propulsion") == []
    # Reopening the persistent collection preserves actual vectors.
    reopened = KnowledgeBase(Settings(data_dir=tmp_path))
    assert reopened.collection.count() == built["chunks"]
    print({"dimensions": built["dimensions"], "chunks": built["chunks"], "retrieved": [s.source_id for s in results]})
