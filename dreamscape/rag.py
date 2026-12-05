"""Local semantic retrieval with source diversity and explicit index freshness."""
import hashlib
import json
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from .config import ROOT, Settings
from .schemas import Source

CORPUS = ROOT / "data" / "research" / "corpus.json"
CATEGORIES = {"scientific", "historical", "project_guidance"}


@lru_cache(maxsize=2)
def load_encoder(model: str, revision: str):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model, revision=revision or None, device="cpu", trust_remote_code=False,
                               cache_folder=str(ROOT / "local_data" / "model_cache"))


@lru_cache(maxsize=64)
def query_vector(model: str, revision: str, text: str):
    # Cache embeddings, never research responses: every retrieval still queries Chroma.
    encoded = load_encoder(model, revision).encode([text], normalize_embeddings=True, show_progress_bar=False)
    return tuple(float(v) for v in encoded[0])


def read_corpus(path=CORPUS):
    sources = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not sources:
        raise ValueError("No source documents")
    required = {"source_id", "title", "author", "url", "category", "section", "license", "text"}
    seen = set()
    for source in sources:
        if not required <= source.keys() or source["category"] not in CATEGORIES:
            raise ValueError("Each source needs complete metadata, license, category and text")
        if source["source_id"] in seen:
            raise ValueError("Source IDs must be unique")
        if not source["text"].strip() or not source["url"].startswith("https://"):
            raise ValueError("Each source needs nonempty text and an HTTPS reference")
        seen.add(source["source_id"])
    return sources


def corpus_signature(sources):
    return hashlib.sha256(json.dumps(sources, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def chunks(text, size=170, overlap=30):
    words = re.sub(r"\s+", " ", text).strip().split()
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk overlap")
    for start in range(0, len(words), size - overlap):
        yield " ".join(words[start:start + size])
        if start + size >= len(words):
            break


def diverse_results(candidates, vectors, limit):
    """MMR over actual vectors; retain one passage per source for breadth."""
    selected, used = [], set()
    remaining = list(range(len(candidates)))
    while remaining and len(selected) < limit:
        def utility(index):
            redundancy = max((sum(float(a) * float(b) for a, b in zip(vectors[index], vectors[j]))
                              for j in selected), default=0)
            return .78 * (1 - candidates[index].distance) - .22 * redundancy
        index = max(remaining, key=utility)
        remaining.remove(index)
        if candidates[index].source_id not in used:
            selected.append(index)
            used.add(candidates[index].source_id)
    return [candidates[i] for i in selected]


class KnowledgeBase:
    def __init__(self, settings: Settings, corpus_path: Path = CORPUS):
        import chromadb
        from chromadb.config import Settings as ChromaSettings
        self.settings, self.corpus_path = settings, Path(corpus_path)
        self.client = chromadb.PersistentClient(path=str(settings.data_dir / "chroma"),
                                               settings=ChromaSettings(anonymized_telemetry=False))
        fingerprint = hashlib.sha256((settings.embedding_model + settings.embedding_revision).encode()).hexdigest()[:12]
        self.collection = self.client.get_or_create_collection("dreamscape_" + fingerprint,
                                                               metadata={"hnsw:space": "cosine"})

    def embed(self, texts):
        return load_encoder(self.settings.embedding_model, self.settings.embedding_revision).encode(
            texts, normalize_embeddings=True, show_progress_bar=False).tolist()

    def status(self):
        sources = read_corpus(self.corpus_path)
        count = self.collection.count()
        fresh = (self.collection.metadata or {}).get("corpus_sha256") == corpus_signature(sources)
        return {"ready": bool(count and fresh), "outdated": bool(count and not fresh), "chunks": count,
                "sources": len(sources), "scientific_sources": sum(s["category"] == "scientific" for s in sources),
                "indexed_at": (self.collection.metadata or {}).get("indexed_at")}

    def build(self, corpus: Path | None = None, rebuild=False):
        path = Path(corpus) if corpus else self.corpus_path
        sources = read_corpus(path)
        ids, docs, metadata = [], [], []
        for source in sources:
            for i, text in enumerate(chunks(source["text"])):
                chunk_id = f'{source["source_id"]}:{i}'
                ids.append(chunk_id); docs.append(text)
                metadata.append({k: str(v) for k, v in source.items() if k != "text"} | {"chunk_id": chunk_id})
        vectors = self.embed(docs)
        existing = self.collection.get()["ids"]
        if rebuild and existing:
            self.collection.delete(ids=existing)
        self.collection.upsert(ids=ids, documents=docs, embeddings=vectors, metadatas=metadata)
        stale = sorted(set(existing) - set(ids))
        if stale and not rebuild:
            self.collection.delete(ids=stale)
        # Chroma treats hnsw:* keys as configuration mutations, even if unchanged.
        # The index's cosine configuration is already persisted at creation.
        descriptive = {key: value for key, value in (self.collection.metadata or {}).items()
                       if not key.startswith("hnsw:")}
        self.collection.modify(metadata={**descriptive,
                                         "corpus_sha256": corpus_signature(sources),
                                         "indexed_at": datetime.now(timezone.utc).isoformat()})
        self.corpus_path = path
        return {"chunks": len(ids), "sources": len(sources), "dimensions": len(vectors[0]),
                "collection": self.collection.name}

    def retrieve(self, query: str, category: str | None = None):
        if not self.collection.count():
            raise ValueError("Research index missing. Run python -m dreamscape.cli index --rebuild")
        if not self.status()["ready"]:
            raise ValueError("Research index is outdated. Rebuild it from Research library or the indexing command.")
        if category is not None and category not in CATEGORIES:
            raise ValueError("Unknown source category")
        query = " ".join(query.split())[:1200]
        if not query:
            return []
        kwargs = {"where": {"category": category}} if category else {}
        vector = query_vector(self.settings.embedding_model, self.settings.embedding_revision, query)
        result = self.collection.query(query_embeddings=[list(vector)],
                                       n_results=min(self.settings.top_k * 4, self.collection.count()),
                                       include=["documents", "metadatas", "distances", "embeddings"], **kwargs)
        candidates, vectors = [], []
        for text, meta, distance, embedding in zip(result["documents"][0], result["metadatas"][0],
                                                   result["distances"][0], result["embeddings"][0]):
            if distance <= self.settings.max_distance:
                candidates.append(Source(**meta, text=text, distance=float(distance)))
                vectors.append(embedding)
        return diverse_results(candidates, vectors, self.settings.top_k)

    def details(self, source_id):
        result = self.collection.get(where={"source_id": source_id}, include=["metadatas"])
        return result["metadatas"][0] if result["ids"] else {"error": "Unknown source"}
