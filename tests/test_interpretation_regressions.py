"""Regression fixtures for the reported live scenarios. No live provider calls."""
import json

import pytest

from dreamscape.presentation import EVIDENCE, build_reflection
from dreamscape.reflection import ANCHOR_OVERLAP_ISSUE, anchor_overlap, reflection_problems
from dreamscape.schemas import Evaluation, FinalInterpretation
from dreamscape.state import DreamState
from .test_sparse import DECLINE, answer_draft, trace
from .test_interpretation_contract import fixture


BRIDGE = ("I dreamed that I was standing on a bridge above a dark river. I wanted to cross it, but the bridge became "
          "narrower with every step. My friends were waiting on the other side, yet I couldn't reach them. Eventually, "
          "I stopped and looked down at the water.")
FLIGHT = ("I dreamed that I was flying above a beautiful city at sunrise. I felt completely free and could control "
          "where I was going. When I landed, my family and friends were waiting for me and celebrating.")
HOME = ("I dreamed that I returned to my childhood home. Everything looked familiar, but the rooms were much smaller "
        "than I remembered. I found an old photograph of my family. I felt happy looking at it, but when I tried to "
        "leave the house, I realized I didn't want to go.")


def bridge_case():
    state = DreamState(session_id="bridge", user_id="alice", dream_text=BRIDGE,
        dream_emotions="Fear, hesitation, frustration and loneliness.",
        daily_life_context="I am approaching graduation and uncertain about my future career. Some of my friends have already received job offers, and I feel that I am falling behind.",
        reported_mood="Anxious, uncertain and under pressure.")
    draft = FinalInterpretation(dream_anchor="the bridge became narrower with every step", personal_anchor="I feel that I am falling behind",
        dream_summary="You tried to cross to friends waiting beyond a narrowing bridge.",
        best_supported="As the bridge became narrower, getting closer to your friends took more effort. That may fit your sense of falling behind as graduation approaches.",
        why_this_fits="Stopping to look down interrupts the effort to catch up, leaving room to consider what moving forward at your own pace might look like.",
        main_themes=["Perceived barriers to progress"], waking_connections=[], journal_patterns=[], alternatives=[],
        uncertainty="The dream cannot tell you whether your career options have changed.")
    return state, draft


def paraphrase(draft):
    return draft.model_copy(update={"best_supported": "The increasingly difficult crossing may express your uncertainty about entering professional life while friends seem further ahead."})


def test_bridge_paraphrase_fails_but_grounded_exact_word_forms_pass():
    state, draft = bridge_case()
    assert reflection_problems(paraphrase(draft), state) == [ANCHOR_OVERLAP_ISSUE]
    assert reflection_problems(draft, state) == []
    assert anchor_overlap(draft)[1:] == ({"bridge", "became", "narrower"}, 2)


@pytest.mark.parametrize("reading,explanation,expected", [
    ("You said the bridge became narrower with every step.", "The bridge became narrower with every step.", "retells"),
    ("You may be thinking about repairing a bicycle or buying a new kitchen table.", "The city traffic could relate to choosing new furniture.", ANCHOR_OVERLAP_ISSUE),
])
def test_overlap_does_not_replace_the_other_quality_checks(reading, explanation, expected):
    state, draft = bridge_case()
    draft = draft.model_copy(update={"best_supported": reading, "why_this_fits": explanation})
    assert any(expected in issue for issue in reflection_problems(draft, state))


@pytest.mark.parametrize("fix", [True, False])
def test_bridge_rewrite_uses_actionable_overlap_guidance_once(setup_session, fix):
    state, draft = bridge_case()
    session, provider, *_ = setup_session()
    invoke = provider.invoke

    def response(messages):
        result = invoke(messages)
        if provider.phase == "structured" and provider.schema is Evaluation:
            result["parsed"].interpretation = paraphrase(draft)
        elif provider.phase == "structured" and provider.schema is FinalInterpretation:
            payload = json.loads(messages[1].content)
            guidance = payload["repair_guidance"]
            assert guidance["required_corrections"] == [ANCHOR_OVERLAP_ISSUE]
            assert guidance["anchor"]["selected_quote"] == draft.dream_anchor
            assert guidance["anchor"]["quote_found"]
            assert {"bridge", "narrower"} <= set(guidance["anchor"]["eligible_content_words"])
            assert guidance["anchor"]["used_content_words"] == []
            assert guidance["anchor"]["minimum_distinct_words"] == 2
            assert "reviewed hypothesis" in guidance["anchor"]["instruction"]
            result["parsed"] = (draft.model_copy(update={"dream_anchor": "I stopped and looked down at the water",
                                                        "personal_anchor": None}) if fix else paraphrase(draft))
        return result

    provider.invoke = response
    final = DreamState.model_validate(session.start(state).values)
    report, = trace(final, "reflection_quality")
    assert report["initial_issues"] == [ANCHOR_OVERLAP_ISSUE]
    assert report["rewrite_attempted"] and report["fallback_used"] is not fix
    attempts = trace(final, "request_diagnostic")
    assert final.model_calls == len(provider.inputs) == len(attempts) == 6
    assert [event["request_number"] for event in attempts] == list(range(1, 7))
    assert attempts[-1]["checks"]["reflection"] == ("passed" if fix else "rejected")
    if fix:
        assert report["outcome"] == "validated" and "your sense of falling behind" in final.final_explanation
        assert final.evaluation.interpretation.dream_anchor == draft.dream_anchor
        assert final.evaluation.interpretation.personal_anchor == draft.personal_anchor
    else:
        assert report["outcome"] == "reflection_validation_failed"
        assert "couldn’t produce a final explanation that passed its checks" in final.final_explanation
        assert "isn’t enough here yet" not in final.final_explanation
        assert "The increasingly difficult crossing" not in final.final_explanation


@pytest.mark.parametrize("dream,decline", [("I drank water.", False), ("I saw a door.", True)])
def test_exact_sparse_examples_use_the_existing_clarification_flow(setup_session, dream, decline):
    session, provider, *_ = setup_session()
    invoke = provider.invoke

    def response(messages):
        result = invoke(messages)
        if not decline and provider.phase == "structured" and provider.schema is Evaluation:
            result["parsed"].interpretation = answer_draft()
        return result

    provider.invoke = response
    state = DreamState(session_id="sparse", user_id="alice", dream_text=dream)
    paused = session.start(state)
    assert paused.next == ("clarification",) and paused.values["follow_up_question"]
    reply = DECLINE if decline else ("In the dream I was in a desert and the water tasted like salt, I felt relieved and then panicked. "
                                      "I've been training for a marathon")
    final = DreamState.model_validate(session.resume(state.session_id, reply).values)
    assert final.clarification_count == 1 and final.execution_status == "finished"
    if decline:
        assert trace(final, "sparse_input")[-1]["outcome"] == "open_ending"
        assert "isn’t enough here yet" in final.final_explanation and "passed its checks" not in final.final_explanation
    else:
        assert final.evaluation.interpretation.dream_anchor == "the water tasted like salt"
        assert trace(final, "reflection_quality")[-1]["outcome"] == "validated"
    assert not any(call["schema"] is FinalInterpretation for call in provider.inputs)


def test_achievement_case_stays_positive():
    state, draft = bridge_case()
    state = state.model_copy(update={"dream_text": FLIGHT, "dream_emotions": "Joy, freedom, confidence, excitement and pride.",
        "daily_life_context": "I recently completed a difficult university project after working on it for several months. I feel proud of my progress and excited about my future.",
        "reported_mood": "Optimistic, motivated and satisfied."})
    draft = draft.model_copy(update={"dream_anchor": "when I landed, my family and friends were waiting for me and celebrating",
        "personal_anchor": "I recently completed a difficult university project", "dream_summary": FLIGHT,
        "best_supported": "When you landed and found your family and friends celebrating, the sense of freedom became something you could share. That may fit the satisfaction of finishing a project you worked hard on.",
        "why_this_fits": "Choosing where to fly gives the dream a sense of agency, while the welcome makes the achievement feel recognized.",
        "main_themes": ["Achievement after sustained effort", "Shared recognition"],
        "uncertainty": "The timing makes this connection plausible, but your own associations with flight may matter too."})
    assert reflection_problems(draft, state) == []
    assert "Shared recognition" in build_reflection(Evaluation(next_action="FINISH", reason="Fixture", interpretation=draft), state).markdown()


def test_relocation_case_keeps_mixed_feelings_and_reviewed_alternative():
    state, evaluation = fixture("mixed_sources")
    state.dream_text = HOME
    state.dream_emotions = "Nostalgia, happiness, sadness and hesitation."
    state.daily_life_context = "I am considering moving abroad for work. I am excited about the opportunity, but I am also worried about leaving my family and familiar surroundings."
    state.reported_mood = "Hopeful but emotionally conflicted."
    state.research.hypotheses[1].dream_support = ["I found an old photograph of my family"]
    draft = FinalInterpretation(dream_anchor="the rooms were much smaller than I remembered", dream_summary=HOME,
        personal_anchor="I am considering moving abroad for work", reflection_title="A different sense of home",
        best_supported="The rooms being smaller than you remembered could suggest that a familiar place feels different when you return to it. Your hesitation about leaving may fit the pull of home as you consider moving abroad.",
        why_this_fits="Recognizing the house but noticing a change gives the scene room for affection and uncertainty at the same time.",
        main_themes=["Balancing opportunity and belonging"], waking_connections=[], journal_patterns=[], alternatives=[],
        emotional_insight="Happiness at the photograph and hesitation about leaving let warmth and uncertainty sit together.",
        uncertainty="The dream leaves open what the change in room size means to you.",
        alternative_readings=[{"hypothesis_id": "H2", "dream_detail": "I found an old photograph of my family",
            "reading": "An alternative is that the photograph draws your attention to a particular older memory.",
            "distinction": "If one event came to mind on waking, memory might matter more for this scene than the coming move."}])
    evaluation.interpretation = draft
    assert reflection_problems(draft, state, evaluation) == []
    markdown = build_reflection(evaluation, state).markdown()
    assert "particular older memory" in markdown and "Balancing opportunity and belonging" in markdown
    assert "restrictive" not in markdown and "Historical perspective" in markdown


def test_unapplied_evidence_is_labeled_as_reference_and_urls_survive_export():
    state, evaluation = fixture("mixed_sources")
    document = build_reflection(evaluation, state)
    evidence = dict(document.sections)[EVIDENCE]
    applied, references = evidence.split("**Reviewed references**")
    assert "Possible connection" in applied and "**Limit.**" in applied
    assert "Historical perspective" in references and "Possible connection" not in references
    assert all(url in document.markdown() for _, url in document.source_links)
