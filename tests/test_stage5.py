"""Authored synthetic reflections exercise contracts; they are not Gemini quality measurements."""
from dataclasses import dataclass
import json

import pytest
from pydantic import ValidationError

from dreamscape.config import Settings
from dreamscape.presentation import build_reflection
from dreamscape.reflection import open_reflection, reflection_problems
from dreamscape.schemas import (Assessment, CitationEvidence, Criteria, Evaluation, FinalInterpretation, Hypothesis,
                                Research, Source)
from dreamscape.state import DreamState
from .fakes import TEXT


@dataclass(frozen=True)
class Case:
    title: str
    dream: str
    emotions: str
    waking: str
    anchor: str
    reading: str
    why: str
    element: str = ""
    meaning: str = ""
    connection: str = ""
    emotional: str = ""
    waking_link: str = ""


CASES = {
    "academic": Case(
        "Searching for a way forward", "I was late for an exam. I searched empty corridors and my phone stopped working.",
        "Anxiety and frustration", "I have four exams and two deadlines next week.", "I searched empty corridors",
        "Being late for the exam while searching empty corridors could reflect the strain of trying to prepare without a clear next step. "
        "When your phone stops working, even checking where to go becomes harder.",
        "The empty corridors prolong the search when time already matters. That tension resembles the challenge of deciding what to work on first when several obligations come due together.",
        "Empty corridors", "The repeated search may express uncertainty about what to do first.",
        "An approaching exam gives the otherwise open-ended search a deadline.",
        "Anxiety fits the sense that time is slipping away. Frustration adds something different: you are already trying to solve the problem, and another option closes when the phone stops working.",
        "Having four exams and two deadlines in the same week makes the corridor search a plausible image of deciding where to direct your effort."),
    "relationship": Case(
        "Staying connected at a distance", "I stood across a river while my friend waved from a bridge that was closed.",
        "Sadness", "My friend and I disagreed about visiting this month.", "my friend waved from a bridge that was closed",
        "Seeing your friend wave across the closed bridge could express a wish to remain connected when reaching each other feels difficult. The wave leaves room for goodwill even though the route between you is blocked.",
        "The bridge creates distance without removing your friend from view, giving the moment a mixture of openness and frustration.",
        "The closed bridge", "The closed route could stand for a practical barrier between you.",
        "Your friend's wave makes the barrier feel different from an outright goodbye.",
        "The sadness makes sense alongside the wave: you can still see a sign of connection while being unable to cross.",
        "The disagreement about visiting gives the closed crossing a concrete context. It leaves open whether the obstacle feels logistical or emotional."),
    "recurring": Case(
        "At the familiar threshold", "Again I walked to the platform and the locked gate blocked my way to the train.",
        "Frustration", "My application is waiting for a decision.", "the locked gate blocked my way to the train",
        "Arriving at the locked gate again could capture how it feels to do what you can and still wait for permission to move forward. The train is nearby, which makes the remaining obstacle feel especially frustrating.",
        "You have reached the platform, so the dream's tension rests on the last step being out of your hands.",
        "Locked gate", "The barrier may give shape to a pause you cannot resolve by moving faster.",
        "The train remains in reach visually, so getting there and being allowed through are separate experiences."),
    "positive": Case(
        "Finishing together", "I fitted the last piece into a model and my teammates cheered.", "Pride and relief",
        "We finished our group project yesterday.", "I fitted the last piece into a model",
        "Fitting the last piece into the model may reflect the satisfaction of seeing your effort become something complete. The cheering might make that satisfaction feel shared.",
        "The timing matters: the celebration follows a tangible completion, so the two moments tie personal progress to being recognized by the group.",
        "The last piece", "Fitting it could express relief that the remaining uncertainty is resolved.",
        "Your teammates cheer at the finishing moment, making completion a shared experience.",
        "Pride fits the act of completing the build. Relief adds a sense of release, as if the pressure ended when the last piece settled.",
        "Having just finished a group project gives the model and the cheering a possible waking-life parallel."),
    "limited": Case(
        "Waiting for an opening", "I waited in the rain while the shop stayed closed.", "", "", "the shop stayed closed",
        "Waiting outside while the shop stayed closed could capture the experience of being willing to act once something changes. Your dream gives that pause a setting but leaves its waking context open.",
        "The rain makes waiting more effortful, so the closed shop matters as an obstacle to taking shelter or going forward."),
    "ambiguous": Case("", "I noticed a patch of color.", "", "", "a patch of color", "", ""),
    "unrelated": Case(
        "A brief moment of stillness", "A bicycle rolled past a lake. Later I found a spoon under a cushion.", "Curiosity", "",
        "A bicycle rolled past a lake", "Watching the bicycle roll past the lake might reflect curiosity about movement you were simply observing. You may have a separate association with the spoon, and the dream leaves that detail open.",
        "The bicycle keeps moving while you remain a witness; that contrast provides a narrower reading than forcing both scenes together."),
    "sensitive": Case(
        "Making space to step back", "Voices grew louder, so I stepped outside and found a quiet bench.", "Unease then relief", "",
        "I stepped outside and found a quiet bench", "Stepping outside to the quiet bench may express your relief at finding some distance when a situation becomes intense. The dream leaves the source of the unease open.",
        "The change in sound follows your own action, so the dream places some control in choosing when to leave.",
        emotional="Unease rises while the voices grow louder. Relief follows when you can step outside and sit somewhere quiet."),
}


def fixture(key, *, with_sources=False):
    case = CASES["academic" if key == "mixed_sources" else key]
    state = DreamState(session_id="stage5-fixture", user_id="synthetic", dream_text=case.dream,
                       dream_emotions=case.emotions, daily_life_context=case.waking)
    if key == "ambiguous":
        interpretation = open_reflection(state)
    else:
        elements = ([{"element": case.element, "dream_detail": case.anchor,
                      "possible_meaning": case.meaning, "why_it_fits": case.connection}] if case.element else [])
        interpretation = FinalInterpretation(
            reflection_title=case.title, dream_anchor=case.anchor, personal_anchor=case.waking or None,
            best_supported=case.reading, why_this_fits=case.why, dream_summary=case.dream,
            dream_element_insights=elements, emotional_insight=case.emotional or None,
            waking_connections=[case.waking_link] if case.waking_link else [], journal_patterns=[],
            main_themes=[], alternatives=[], uncertainty="The details support a possibility and leave the dream's cause open.")
    if key in {"academic", "mixed_sources"}:
        interpretation = FinalInterpretation.model_validate({**interpretation.model_dump(),
            "reflection_subtitle": "Finding a next step under pressure",
            "reflective_question": "What would make your next decision about preparing for exams feel clearer?",
            "dream_element_insights": [*interpretation.model_dump()["dream_element_insights"],
                {"element": "Phone stops working", "dream_detail": "my phone stopped working",
                 "possible_meaning": "Losing the phone may make an already uncertain situation feel harder to navigate.",
                 "why_it_fits": "The corridors leave you without a clear route; losing the phone removes a way to check it."}],
        })
    evaluation = Evaluation(next_action="FINISH", reason="Synthetic fixture", interpretation=interpretation)
    if with_sources or key == "mixed_sources":
        sources = [Source(source_id="S1", title="Synthetic continuity study", author="Fixture",
                          url="https://example.invalid/continuity", category="scientific", section="Example",
                          chunk_id="S1:0", text=TEXT, distance=.1)]
        if key == "mixed_sources":
            sources.append(Source(source_id="HIST", title="Synthetic historical note", author="Fixture",
                                  url="https://example.invalid/historical", category="historical", section="Example",
                                  chunk_id="HIST:0", text="A historical lens considers a story's recurring imagery.", distance=.2))
        hypotheses, assessments = [], []
        for index, source in enumerate(sources, 1):
            hypothesis_id = f"H{index}"
            hypotheses.append(Hypothesis(hypothesis_id=hypothesis_id, perspective=source.category,
                explanation="Synthetic assessed reading", dream_support=[case.anchor] if index == 1 else ["my phone stopped working"],
                waking_support=[case.waking], source_ids=[source.source_id], assumptions=[], limitations=[],
                evidence_type="research-informed" if index == 1 else "historical/theoretical"))
            assessments.append(Assessment(hypothesis_id=hypothesis_id,
                criteria=Criteria(dream_consistency=.8, personal_consistency=.7, source_support=.6, assumption_avoidance=.8),
                justification="Synthetic affirmative review",
                citation_evidence=[CitationEvidence(source_id=source.source_id,
                    claim="Dream reports can reflect waking concerns" if index == 1 else "A historical lens explores recurring imagery",
                    supporting_passage=source.text.split(".")[0] + ".", supports_claim=True, justification="Fixture evidence")]))
        state.research = Research(hypotheses=hypotheses)
        state.retrieved_sources = sources
        evaluation.preferred_hypothesis_id = "H1"
        evaluation.hypothesis_evaluations = assessments
        evaluation.supporting_source_ids = [source.source_id for source in sources]
        details = {**evaluation.interpretation.model_dump(), "research_connections": [{"source_id": "S1",
            "reviewed_claim": "Dream reports can reflect waking concerns",
            "personal_application": "The overlapping deadlines give a concrete context for the urgency in the dream.",
            "limitation": "The study does not establish the cause of this individual dream."}]}
        if key == "mixed_sources":
            details["alternative_readings"] = [{"hypothesis_id": "H2", "dream_detail": "my phone stopped working",
                "reading": "Loss of a way to communicate may matter more than the exam setting in this reading.",
                "distinction": "That emphasis would be more plausible if being unable to reach anyone stood out after waking."}]
        evaluation.interpretation = FinalInterpretation.model_validate(details)
    return state, evaluation


@pytest.mark.parametrize("key", [*CASES, "mixed_sources"])
def test_synthetic_reflection_contracts(key):
    state, evaluation = fixture(key, with_sources=key == "academic")
    draft = FinalInterpretation.model_validate_json(evaluation.interpretation.model_dump_json())
    assert reflection_problems(draft, state, evaluation) == []
    document = build_reflection(evaluation, state)
    markdown = document.markdown()
    assert markdown.startswith("## ") and "Uncertainty and limitations" in markdown
    assert ("Your emotional landscape" in markdown) == bool(draft.emotional_insight)
    assert ("Another possible perspective" in markdown) == bool(draft.alternative_readings)
    if key == "ambiguous":
        assert "meaning of your dream remains open" in markdown and "Understanding your dream elements" not in markdown
    if key == "mixed_sources":
        assert "Scientific research" in markdown and "Historical perspective" in markdown
        assert {url for _, url in document.source_links} == {"https://example.invalid/continuity", "https://example.invalid/historical"}


def test_legacy_fields_are_backward_compatible():
    state, evaluation = fixture("positive")
    payload = evaluation.interpretation.model_dump(exclude={"reflection_title", "reflection_subtitle",
        "dream_element_insights", "emotional_insight", "alternative_readings", "research_connections"})
    legacy = FinalInterpretation.model_validate(payload)
    assert not reflection_problems(legacy, state)
    assert legacy.reflection_title is None and not legacy.dream_element_insights and not legacy.research_connections


@pytest.mark.parametrize("mutation,problem", [
    ({"dream_detail": "the school explodes"}, "verbatim"),
    ({"hypothesis_id": "H1"}, "currently assessed"),
    ({"hypothesis_id": "rejected-earlier"}, "currently assessed"),
    ({"dream_detail": "I searched empty corridors"}, "its own dream evidence"),
])
def test_rejects_unreviewed_or_ungrounded_alternative(mutation, problem):
    state, evaluation = fixture("mixed_sources")
    draft = evaluation.interpretation
    draft.alternative_readings[0] = draft.alternative_readings[0].model_copy(update=mutation)
    assert any(problem in issue for issue in reflection_problems(draft, state, evaluation))


@pytest.mark.parametrize("source_id", ["INVENTED", "HIST"])
def test_research_application_requires_reviewed_preferred_source(source_id):
    state, evaluation = fixture("mixed_sources")
    draft = evaluation.interpretation
    draft.research_connections[0].source_id = source_id
    assert any("preferred hypothesis" in issue for issue in reflection_problems(draft, state, evaluation))


def test_existing_source_cannot_license_an_unreviewed_claim():
    state, evaluation = fixture("mixed_sources")
    draft = evaluation.interpretation
    draft.research_connections[0].reviewed_claim = "Dreams predict exam results"
    assert any("source and claim pairs" in issue for issue in reflection_problems(draft, state, evaluation))


def test_rejects_invented_dream_detail_and_unauthorized_personal_anchor():
    state, evaluation = fixture("mixed_sources")
    draft = evaluation.interpretation
    draft.dream_element_insights[0].dream_detail = "a missing book"
    state.journal_matches = {"daily": [{"text": "A private detail"}]}
    draft.personal_anchor = "A private detail"
    issues = reflection_problems(draft, state, evaluation)
    assert any("verbatim" in issue for issue in issues) and any("personal_anchor is absent" in issue for issue in issues)


def test_limits_and_optional_sections():
    state, evaluation = fixture("academic")
    draft = evaluation.interpretation
    with pytest.raises(ValidationError):
        FinalInterpretation.model_validate({**draft.model_dump(), "dream_element_insights": draft.model_dump()["dream_element_insights"] * 3})
    draft.best_supported = "a word " * 50
    assert any("80 words" in issue for issue in reflection_problems(draft, state, evaluation))
    settings = Settings()
    assert (settings.max_requests, settings.max_iterations, settings.max_clarifications, settings.max_revisions,
            settings.max_tool_calls, settings.timeout, settings.max_output_tokens) == (16, 15, 1, 1, 4, 60, 4000)


@pytest.mark.parametrize("mode,expected_count", [("valid", 5), ("repair", 6), ("invalid", 6)])
def test_extended_reflection_uses_existing_requests_and_fallback(setup_session, mode, expected_count):
    state, evaluation = fixture("academic")
    session, provider, *_ = setup_session()
    state.user_id = session.user_id
    invoke = provider.invoke

    def with_stage_five(messages):
        result = invoke(messages)
        if provider.phase == "structured" and provider.schema in {Evaluation, FinalInterpretation}:
            draft = evaluation.interpretation.model_copy(deep=True)
            if mode == "invalid" or (mode == "repair" and provider.schema is Evaluation):
                draft.dream_element_insights[0].dream_detail = "a detail the user never shared"
            if provider.schema is Evaluation:
                result["parsed"].interpretation = draft
            else:
                assert json.loads(messages[1].content)["reviewed_hypothesis"]["hypothesis_id"] == "H1"
                result["parsed"] = draft
        return result

    provider.invoke = with_stage_five
    final = DreamState.model_validate(session.start(state).values)
    requests = [event for event in final.agent_trace if event["event"] == "request_diagnostic"]
    assert final.execution_status == "finished"
    assert len(requests) == len(provider.inputs) == final.model_calls == expected_count
    assert [event["request_number"] for event in requests] == list(range(1, expected_count + 1))
    assert requests[-1]["checks"]["reflection"] == ("rejected" if mode == "invalid" else "passed")
    if mode != "valid":
        assert requests[-1]["schema"] == "FinalInterpretation"
        assert requests[-2]["checks"]["reflection"] == "rejected"
    if mode == "invalid":
        # Only the invented optional element is removed; the core reading passed every check and is kept.
        review = next(e for e in reversed(final.agent_trace) if e.get("event") == "reflection_quality")
        assert review["salvaged_sections"] == ["dream_element_insights"] and not review["fallback_used"]
        assert final.evaluation.interpretation.reading_status == "tentative"
        assert [i.dream_detail for i in final.evaluation.interpretation.dream_element_insights] == ["my phone stopped working"]
        assert "detail the user never shared" not in final.final_explanation
        assert "Searching for a way forward" in final.final_explanation
    else:
        assert final.evaluation.interpretation.dream_element_insights[0].dream_detail == "I searched empty corridors"
        assert "Searching for a way forward" in final.final_explanation


def test_live_gemini_shape_needs_no_rewrite(setup_session):
    """Regression for the Dec 5 live run: Gemini filled the schema-required legacy `alternatives` list
    alongside alternative_readings and changed case/punctuation in a quote. Neither is a grounding failure."""
    state, evaluation = fixture("academic")
    session, provider, *_ = setup_session()
    state.user_id = session.user_id
    invoke = provider.invoke

    def live_shape(messages):
        result = invoke(messages)
        if provider.phase == "structured" and provider.schema is Evaluation:
            draft = evaluation.interpretation.model_copy(deep=True)
            draft.alternatives = ["Losing the phone could matter more than the exam itself."]
            draft.dream_anchor = "i searched empty corridors"
            draft.dream_element_insights[0].dream_detail = "I searched empty corridors."
            draft.dream_element_insights[1].dream_detail = "My phone stopped working."
            result["parsed"].interpretation = draft
        return result

    provider.invoke = live_shape
    final = DreamState.model_validate(session.start(state).values)
    review = next(e for e in reversed(final.agent_trace) if e.get("event") == "reflection_quality")
    assert final.execution_status == "finished" and final.model_calls == 5
    assert review["initial_issues"] == [] and not review["rewrite_attempted"] and not review["fallback_used"]
    assert final.evaluation.interpretation.alternatives == []
    assert final.evaluation.interpretation.reading_status == "tentative"
    assert "Searching for a way forward" in final.final_explanation


def test_rewrite_with_blank_core_fields_keeps_reviewed_values():
    from dreamscape.reflection import keep_core
    state, evaluation = fixture("academic")
    draft = evaluation.interpretation
    blank = draft.model_copy(update={"dream_anchor": "", "why_this_fits": ""})
    merged = keep_core(blank, draft)
    assert (merged.dream_anchor, merged.why_this_fits) == (draft.dream_anchor, draft.why_this_fits)
    assert reflection_problems(merged, state, evaluation) == []


def test_quotes_tolerate_case_and_punctuation_but_not_new_words():
    from dreamscape.reflection import quote_in
    dream = "I was late for an exam. I searched empty corridors, and my phone stopped working."
    assert quote_in("i searched empty corridors and my phone", dream)
    assert quote_in("“My phone stopped working”", dream)
    assert not quote_in("I searched the empty corridors", dream)
    assert not quote_in("", dream)


def test_salvage_never_rescues_a_bad_core_reading():
    from dreamscape.reflection import salvage
    state, evaluation = fixture("mixed_sources")
    draft = evaluation.interpretation.model_copy(update={"best_supported": state.dream_text})
    cleaned, _ = salvage(draft, state, evaluation)
    assert any("retells" in issue for issue in reflection_problems(cleaned, state, evaluation))
