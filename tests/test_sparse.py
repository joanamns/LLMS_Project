"""Sparse-input rule: a FINISH on too little material becomes one follow-up question, and a report that
stays thin after it gets an honest open ending. The fake provider always chooses FINISH here."""
import pytest

from dreamscape.config import Settings
from dreamscape.schemas import FinalInterpretation
from dreamscape.state import DreamState

DECLINE = "I prefer not to provide additional information."


def trace(state, event):
    return [item for item in state.agent_trace if item.get("event") == event]


def test_short_dream_asks_one_question_instead_of_finishing(setup_session, input_state):
    session, *_ = setup_session(min_dream_words=20)  # the fixture dream has 11 words
    paused = session.start(input_state)
    state = DreamState.model_validate(paused.values)
    assert any(task.interrupts for task in paused.tasks)
    assert state.next_action == "ASK_USER" and state.follow_up_question
    route = trace(state, "route")[-1]
    assert (route["model_action"], route["effective_action"]) == ("FINISH", "ASK_USER")
    assert route["reason"].startswith("Sparse input:")
    assert trace(state, "sparse_input")[-1]["outcome"] == "ask_user"
    assert state.evaluation.requested_information  # the question node needs it


def test_low_personal_fit_asks_one_question(setup_session, input_state):
    session, *_ = setup_session(min_personal_consistency=.9)  # the fake assesses .8
    paused = session.start(input_state)
    assert any(task.interrupts for task in paused.tasks)
    assert "Personal-context fit 0.80" in trace(DreamState.model_validate(paused.values), "sparse_input")[-1]["reasons"][0]


def test_substantive_answer_lets_a_short_dream_finish(setup_session, input_state):
    session, *_ = setup_session(min_dream_words=20)
    session.start(input_state)
    final = DreamState.model_validate(session.resume(input_state.session_id, "I start a new job tomorrow").values)
    assert final.execution_status == "finished" and final.clarification_count == 1
    assert final.evaluation.interpretation.reading_status == "tentative"
    assert trace(final, "sparse_input")[-1]["outcome"] == "finish"


def test_declined_follow_up_leaves_meaning_open_without_extra_request(setup_session, input_state):
    session, provider, *_ = setup_session(min_dream_words=20)
    state = input_state.model_copy(update={"daily_life_context": ""})
    session.start(state)
    final = DreamState.model_validate(session.resume(state.session_id, DECLINE).values)
    assert final.execution_status == "finished" and not final.error
    assert final.evaluation.interpretation.reading_status == "insufficient_support"
    assert "isn’t enough here yet" in final.final_explanation
    assert trace(final, "sparse_input")[-1]["outcome"] == "open_ending"
    assert not any(call["schema"] is FinalInterpretation for call in provider.inputs)  # no rewrite spent
    assert final.clarification_count == 1  # exactly one question was asked


def test_substantive_answer_gets_a_reading_even_when_fit_stays_weak(setup_session, input_state):
    session, *_ = setup_session(min_personal_consistency=.9)
    session.start(input_state)
    answer = "It was tingly but very satisfying, I felt relief, but there was no water"
    final = DreamState.model_validate(session.resume(input_state.session_id, answer).values)
    assert final.execution_status == "finished"
    assert trace(final, "sparse_input")[-1]["outcome"] == "finish"
    assert "isn’t enough here yet" not in final.final_explanation


@pytest.mark.parametrize("answer", ["no", "idk", DECLINE])
def test_weak_fit_after_an_empty_answer_still_leaves_meaning_open(setup_session, input_state, answer):
    session, *_ = setup_session(min_personal_consistency=.9)
    session.start(input_state)
    final = DreamState.model_validate(session.resume(input_state.session_id, answer).values)
    assert final.evaluation.interpretation.reading_status == "insufficient_support"
    assert trace(final, "sparse_input")[-1]["outcome"] == "open_ending"


def test_defaults_do_not_change_an_adequate_report(setup_session, input_state):
    session, *_ = setup_session()
    final = DreamState.model_validate(session.start(input_state).values)
    assert final.execution_status == "finished" and final.clarification_count == 0
    assert not trace(final, "sparse_input")


def test_thresholds_are_configurable_from_env(monkeypatch):
    monkeypatch.setenv("DREAMSCAPE_MIN_DREAM_WORDS", "3")
    monkeypatch.setenv("DREAMSCAPE_MIN_PERSONAL_CONSISTENCY", "0")
    settings = Settings.from_env()
    assert (settings.min_dream_words, settings.min_personal_consistency) == (3, 0)
    assert (Settings().min_dream_words, Settings().min_personal_consistency) == (6, .6)


def answered_state(answer):
    return DreamState(session_id="sparse-answer", user_id="synthetic", dream_text="I drank water",
                      clarification_answers=[answer])


def answer_draft():
    return FinalInterpretation(
        dream_anchor="the water tasted like salt", personal_anchor="training for a marathon",
        best_supported=("When the water you hoped would refresh you tasted like salt, relief turned into panic. "
                        "That swing could echo how your marathon preparation mixes confidence with worry about running out."),
        why_this_fits="Something meant to restore you fails at the moment you rely on it, mirroring doubts about endurance.",
        dream_summary="I drank water", main_themes=[], waking_connections=[
            "The salty water and the marathon both centre on whether your reserves will hold."],
        journal_patterns=[], alternatives=[], uncertainty="Only one dream detail and one waking concern support this.",
        dream_element_insights=[{"element": "Desert", "dream_detail": "I was in a desert",
                                 "possible_meaning": "A setting with no easy relief can sharpen any sense of need.",
                                 "why_it_fits": "It frames the salty water as the only, and failing, source of comfort."}],
        emotional_insight="You felt relieved and then panicked, so the reading turns on a hope that quickly reverses.")


def test_dream_details_and_feelings_from_a_follow_up_answer_count():
    from dreamscape.reflection import reflection_problems
    answer = ("In the dream I was in a desert and the water tasted like salt, I felt relieved and then panicked. "
              "I've been training for a marathon")
    assert reflection_problems(answer_draft(), answered_state(answer)) == []


def test_a_declined_follow_up_adds_no_quotable_dream_text():
    from dreamscape.reflection import reflection_problems
    issues = reflection_problems(answer_draft(), answered_state(DECLINE))
    assert any("dream_anchor" in issue for issue in issues)
    assert any("verbatim" in issue for issue in issues) and any("emotional_insight" in issue for issue in issues)


def test_feelings_match_across_word_forms_but_not_new_feelings():
    from dreamscape.reflection import reflection_problems
    state = answered_state("The water tasted like salt. I felt relieved and then panicked.")
    draft = answer_draft()
    forms = draft.model_copy(update={"emotional_insight": "The relief and sudden panic give the reading its turn."})
    new = draft.model_copy(update={"emotional_insight": "A quiet sense of shame colours the scene."})
    emotional = lambda d: [i for i in reflection_problems(d, state) if "emotional_insight" in i]
    assert not emotional(forms) and emotional(new)
