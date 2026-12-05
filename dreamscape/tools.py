import re
from collections import Counter
from typing import Literal
from langchain_core.tools import tool
from .schemas import Criteria

WEIGHTS = {"dream_consistency": .25, "personal_consistency": .30,
           "source_support": .30, "assumption_avoidance": .15}


def pattern_frequencies(entries, terms):
    """Custom tool: document frequencies, not repeated-token counts or diagnosis."""
    normalized = list(dict.fromkeys(t.strip().casefold() for t in terms if t.strip()))[:30]
    counts = Counter()
    for entry in entries:
        text = " ".join([entry.get("text", ""), entry.get("mood", ""), *entry.get("tags", [])]).casefold()
        for term in normalized:
            if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text):
                counts[term] += 1
    n = len(entries)
    return {"entry_count": n, "method": "whole-term presence per entry; descriptive only",
            "patterns": [{"term": t, "count": counts[t], "frequency": counts[t] / n if n else 0} for t in normalized]}


def citation_check(cited, retrieved):
    allowed = {s.source_id if hasattr(s, "source_id") else s["source_id"] for s in retrieved}
    return {"valid": sorted(set(cited) & allowed), "invalid": sorted(set(cited) - allowed)}


def score(criteria, weights=None):
    values = Criteria.model_validate(criteria).model_dump()
    weights = weights or WEIGHTS
    if set(weights) != set(values) or any(w < 0 for w in weights.values()) or abs(sum(weights.values()) - 1) > 1e-8:
        raise ValueError("Weights must cover all four criteria and sum to one")
    return round(100 * sum(values[k] * weights[k] for k in values), 2)


class ToolContext:
    """Request-local closures prevent LLM arguments from overriding permissions/users."""
    def __init__(self, state, journals, kb):
        self.state, self.journals, self.kb = state, journals, kb
        self.sources = {s.chunk_id: s for s in state.retrieved_sources}
        self.queries = []
        self.matches = dict(state.journal_matches)
        self.patterns = dict(state.recurring_patterns)
        self.retrieval_performed = False

    def investigator(self):
        def search(kind, query):
            if not self.state.journal_access_allowed:
                return {"error": "Journal access not authorized"}
            rows = self.journals.search(self.state.user_id, kind, query[:500])
            # Bounded snippets reduce disclosure to Gemini.
            rows = [{**r, "text": r["text"][:600]} for r in rows]
            self.matches[kind] = rows
            return rows

        @tool
        def search_dream_journal(query: str) -> list[dict]:
            """Search the consenting active user's saved dreams, returning bounded excerpts."""
            return search("dream", query)

        @tool
        def search_daily_journal(query: str) -> list[dict]:
            """Search the consenting active user's daily-life entries, returning bounded excerpts."""
            return search("daily", query)

        @tool
        def analyze_recurring_patterns(terms: list[str]) -> dict:
            """Calculate whole-term entry frequencies in up to 100 authorized saved dreams."""
            if not self.state.journal_access_allowed:
                return {"error": "Journal access not authorized"}
            self.patterns = pattern_frequencies(self.journals.list(self.state.user_id, "dream", 100), terms)
            return self.patterns
        return [search_dream_journal, search_daily_journal, analyze_recurring_patterns]

    def researcher(self):
        @tool
        def retrieve_dream_research(query: str, perspective: Literal["any", "scientific", "historical"] = "any") -> list[dict]:
            """Retrieve diverse semantic passages. Choose scientific or historical for a specific perspective."""
            results = self.kb.retrieve(query) if perspective == "any" else self.kb.retrieve(query, category=perspective)
            self.retrieval_performed = True
            self.queries.append(query)
            self.sources.update({s.chunk_id: s for s in results})
            return [s.model_dump() for s in results]

        @tool
        def get_source_details(source_id: str) -> dict:
            """Return original indexed metadata for a source ID; no fabricated references."""
            return self.kb.details(source_id)
        return [retrieve_dream_research, get_source_details]

    def evaluator(self):
        @tool
        def validate_citations(source_ids: list[str]) -> dict:
            """Check cited IDs against this investigation's actual retrieved sources, not the whole corpus."""
            return citation_check(source_ids, list(self.sources.values()))

        @tool
        def score_interpretations(criteria: Criteria) -> dict:
            """Compute a weighted heuristic score from justified criterion values; never a probability."""
            return {"score": score(criteria.model_dump()), "weights": WEIGHTS, "probability": False}
        return [validate_citations, score_interpretations]
