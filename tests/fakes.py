"""Explicit test doubles. Never imported by the Streamlit application."""
import json
from langchain_core.messages import AIMessage, ToolMessage
from dreamscape.schemas import (Assessment, CitationEvidence, Criteria, DreamFeatures, Evaluation,
                                FinalInterpretation, Hypothesis, Investigation, Question, Research, Source, WakingFeatures)

TEXT = "Dream reports can reflect waking concerns. Group-level evidence cannot establish an individual's unique meaning."


def reflection_fixture(payload):
    """Fictional explanatory bridge for execution tests, never application inference."""
    context = " ".join([payload["daily_context"], *payload["clarification_answers"]]).strip()
    anchor = " ".join(payload["dream"].split()[:12])
    return FinalInterpretation(
        dream_anchor=anchor, personal_anchor=payload["daily_context"] or None,
        why_this_fits="The difficulty completing the dream task gives a concrete form to possible concerns about readiness. Your waking context makes that link plausible, without proving a hidden motive.",
        dream_summary=payload["dream"], main_themes=["evaluation"],
        waking_connections=[payload["daily_context"], *payload["clarification_answers"]], journal_patterns=[],
        best_supported="Not being able to find what you need for the exam could express uncertainty about meeting expectations. "
                       + ("You shared: " + " ".join(context.split()[:20]) + ". " if context else "Your waking context remains unknown. ")
                       + "This is a possible reading of the obstacle in your dream; your own associations could suggest something different.",
        alternatives=["Other personal associations"], uncertainty="This possible connection does not establish the dream's unique meaning.")


class FakeKB:
    def __init__(self, empty=False):
        self.empty = empty
        self.queries = []

    def retrieve(self, query):
        self.queries.append(query)
        return [] if self.empty else [Source(source_id="S1", title="Synthetic test source", author="Test fixture",
               url="https://example.invalid/synthetic", category="scientific", section="fixture", chunk_id="S1:0", text=TEXT, distance=.2)]

    def details(self, source_id):
        return {"source_id": source_id, "fixture": True}

    def status(self):
        from dreamscape.rag import read_corpus
        sources = read_corpus()
        return {"ready": not self.empty, "outdated": False, "chunks": 0 if self.empty else 1,
                "sources": len(sources), "scientific_sources": sum(s["category"] == "scientific" for s in sources)}


class FakeProvider:
    def __init__(self, mode="normal"):
        self.mode = mode
        self.inputs = []
        self.phase = None
        self.schema = None
        self.tools = []

    def __call__(self, settings):
        return self

    def bind_tools(self, tools, **kwargs):
        self.tools = tools
        self.force = kwargs.get("tool_choice")
        self.phase = "tools"
        return self

    def with_structured_output(self, schema, **kwargs):
        assert kwargs == {"method": "json_schema", "include_raw": True}
        self.schema = schema
        self.phase = "structured"
        return self

    def invoke(self, messages):
        payload = json.loads(messages[1].content)
        self.inputs.append({"phase": self.phase, "schema": self.schema, "payload": payload,
                            "messages": list(messages)})
        if self.mode == "quota":
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        if self.mode == "timeout":
            raise TimeoutError("timed out")
        if self.phase == "tools":
            names = [t.name for t in self.tools]
            if self.mode == "missing_tool" and "retrieve_dream_research" in names:
                return AIMessage(content="No call")
            if "retrieve_dream_research" in names:
                calls = [("retrieve_dream_research", {"query": "waking concerns " + str(payload["investigation"]["waking_life_features"]["recent_events"])})]
            elif "validate_citations" in names:
                calls = [("validate_citations", {"source_ids": [sid for h in payload["research"]["hypotheses"] for sid in h["source_ids"]]})]
            else:
                calls = [("search_dream_journal", {"query": "exam"}), ("search_daily_journal", {"query": "exam"}),
                         ("analyze_recurring_patterns", {"terms": ["exam", "anxious"]})]
            if self.mode == "tool_flood":
                calls = calls * 10
            return AIMessage(content="", tool_calls=[{"name": n, "args": a, "id": f"fixture-{len(self.inputs)}-{i}"} for i, (n, a) in enumerate(calls)])
        if self.mode == "malformed":
            return {"raw": AIMessage(content="invalid"), "parsed": None, "parsing_error": ValueError("fixture")}
        if self.schema is Investigation:
            context = " ".join([payload["daily_context"], *payload["answers"]])
            parsed = Investigation(dream_features=DreamFeatures(themes=["exam"], actions=[payload["dream"]]),
                                   waking_life_features=WakingFeatures(recent_events=[context] if context else []),
                                   missing_context=[] if context else ["recent concerns"])
        elif self.schema is Question:
            parsed = Question(question="Has anything recently made you feel evaluated or under pressure?")
        elif self.schema is Research:
            results = [json.loads(m.content) for m in messages if isinstance(m, ToolMessage) and m.name == "retrieve_dream_research"]
            sources = results[-1] if results else []
            context = str(payload["investigation"]["waking_life_features"]["recent_events"])
            invalid = self.mode == "invalid_citation" and not payload["feedback_to_agent2"]
            parsed = Research(hypotheses=[Hypothesis(hypothesis_id="H1", perspective="continuity",
                              explanation="Possible connection to " + context + ("; revised to remove unsupported certainty" if payload["feedback_to_agent2"] else ""), dream_support=["exam"], waking_support=[context],
                              source_ids=["FAKE-ID"] if invalid else ["S1"] if sources else [], assumptions=[],
                              limitations=["No individual causal inference"], evidence_type="research-informed" if sources else "speculative")],
                              changes=["Removed unsupported claim after evaluator feedback"] if payload["feedback_to_agent2"] else [])
        elif self.schema is FinalInterpretation:
            parsed = reflection_fixture(payload)
            if self.mode == "always_echo":
                parsed.best_supported = payload["dream"] + " " + payload["daily_context"]
                parsed.why_this_fits = payload["dream"] + " " + payload["daily_context"]
        else:
            assert self.schema is Evaluation
            h = payload["research"]["hypotheses"][0]
            evidence = [CitationEvidence(source_id="S1", claim="Dream reports can reflect waking concerns",
                                         supporting_passage="Dream reports can reflect waking concerns.", supports_claim=True,
                                         justification="The synthetic passage states this observation.")] if payload["sources"] else []
            action = "FINISH"
            if self.mode in ("clarification", "always_ask") and not payload["clarification_answers"]:
                action = "ASK_USER"
            if self.mode == "always_ask":
                action = "ASK_USER"
            if self.mode == "revision" and not any("changes" in r for r in payload["prior_decisions"]):
                action = "RESEARCH_AGAIN"
            if self.mode == "always_revise":
                action = "RESEARCH_AGAIN"
            parsed = Evaluation(next_action=action, reason="Fixture decision", preferred_hypothesis_id="H1",
                                requested_information="Recent sources of pressure" if action == "ASK_USER" else None,
                                feedback_to_agent1="Clarify recent concerns" if action == "ASK_USER" else None,
                                feedback_to_agent2="Remove unsupported certainty in H1" if action == "RESEARCH_AGAIN" else None,
                                supporting_source_ids=["S1"] if evidence else [],
                                hypothesis_evaluations=[Assessment(hypothesis_id="H1", criteria=Criteria(dream_consistency=.8,
                                personal_consistency=.8, source_support=.7 if evidence else 0, assumption_avoidance=.9),
                                justification="Fixture evidence assessment", citation_evidence=evidence)],
                                interpretation=reflection_fixture(payload) if action == "FINISH" else None)
            if parsed.interpretation:
                if self.mode in {"echo", "always_echo"}:
                    parsed.interpretation.best_supported = payload["dream"] + " " + payload["daily_context"]
                    parsed.interpretation.why_this_fits = payload["dream"] + " " + payload["daily_context"]
                elif self.mode == "source_copy":
                    parsed.interpretation.best_supported = TEXT
                elif self.mode == "invented_anchor":
                    parsed.interpretation.personal_anchor = "My parents are divorcing"
        return {"raw": AIMessage(content=parsed.model_dump_json()), "parsed": parsed, "parsing_error": None}
