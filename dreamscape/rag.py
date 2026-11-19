"""Real local MiniLM embeddings and persistent Chroma, without cloud embeddings."""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from .config import ROOT, Settings
from .schemas import Source


@lru_cache(maxsize=2)
def load_encoder(model: str, revision: str):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model, revision=revision or None, device="cpu", trust_remote_code=False,
                               cache_folder=str(ROOT / "local_data" / "model_cache"))


def chunks(text, size=170, overlap=30):
    words = re.sub(r"\s+", " ", text).strip().split()
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk overlap")
    for start in range(0, len(words), size - overlap):
        yield " ".join(words[start:start + size])
        if start + size >= len(words):
            break


class KnowledgeBase:
    def __init__(self, settings: Settings):
        import chromadb
        from chromadb.config import Settings as ChromaSettings
        self.settings = settings
        self.client = chromadb.PersistentClient(path=str(settings.data_dir / "chroma"),
                                               settings=ChromaSettings(anonymized_telemetry=False))
        fingerprint = hashlib.sha256((settings.embedding_model + settings.embedding_revision).encode()).hexdigest()[:12]
        self.collection = self.client.get_or_create_collection("dreamscape_" + fingerprint,
                                                               metadata={"hnsw:space": "cosine"})

    def embed(self, texts):
        encoder = load_encoder(self.settings.embedding_model, self.settings.embedding_revision)
        return encoder.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()

    def build(self, corpus: Path = ROOT / "data" / "research" / "corpus.json", rebuild=False):
        sources = json.loads(corpus.read_text(encoding="utf-8"))
        if not sources:
            raise ValueError("No source documents")
        required = {"source_id", "title", "author", "url", "category", "section", "license", "text"}
        seen = set()
        for source in sources:
            if not required <= source.keys() or source["category"] not in {"scientific", "historical", "project_guidance"}:
                raise ValueError("Each source needs complete metadata, license, category and text")
            if source["source_id"] in seen:
                raise ValueError("Source IDs must be unique")
            seen.add(source["source_id"])
        ids, docs, metadata = [], [], []
        for source in sources:
            for i, text in enumerate(chunks(source["text"])):
                chunk_id = f'{source["source_id"]}:{i}'
                ids.append(chunk_id); docs.append(text)
                metadata.append({k: str(v) for k, v in source.items() if k != "text"} | {"chunk_id": chunk_id})
        if not docs:
            raise ValueError("Documents contain no text")
        vectors = self.embed(docs)
        if rebuild and self.collection.count():
            self.collection.delete(ids=self.collection.get()["ids"])
        self.collection.upsert(ids=ids, documents=docs, embeddings=vectors, metadatas=metadata)
        return {"chunks": len(ids), "dimensions": len(vectors[0]), "collection": self.collection.name}

    def retrieve(self, query: str):
        if not self.collection.count():
            raise ValueError("Research index missing. Run python -m dreamscape.cli index")
        result = self.collection.query(query_embeddings=self.embed([query[:1200]]),
                                       n_results=min(self.settings.top_k, self.collection.count()),
                                       include=["documents", "metadatas", "distances"])
        return [Source(**meta, text=text, distance=float(distance))
                for text, meta, distance in zip(result["documents"][0], result["metadatas"][0], result["distances"][0])
                if distance <= self.settings.max_distance]

    def details(self, source_id):
        result = self.collection.get(where={"source_id": source_id}, include=["metadatas"])
        return result["metadatas"][0] if result["ids"] else {"error": "Unknown source"}
