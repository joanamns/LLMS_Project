"""Grounding and obvious-copy checks. These heuristics do not prove semantic insight."""
import re

from .schemas import FinalInterpretation


STOP = set("a an the i me my myself we us our you your yours it its this that these those is are was were be been being "
           "am have has had do does did of to in on at for from with and or but so as if then than not no can could "
           "may might would should will about said say told shared described dream dreaming feel feeling feels "
           "seem seems perhaps possible possibly suggests suggest reflect reflects".split())


def normalized(value):
    return " ".join(value.casefold().split())


def words(value):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?", value.casefold(), flags=re.UNICODE)


def content(value):
    return {word for word in words(value) if word not in STOP and len(word) > 2}


def copied_fraction(text, originals, size=6):
    tokens = words(text)
    chunks = [tuple(tokens[i:i + size]) for i in range(len(tokens) - size + 1)]
    if not chunks:
        return 0
    existing = set()
    for original in originals:
        source = words(original)
        existing.update(tuple(source[i:i + size]) for i in range(len(source) - size + 1))
    return sum(chunk in existing for chunk in chunks) / len(chunks)


def personal_inputs(state):
    values = [state.daily_life_context, state.dream_emotions, state.reported_mood, *state.clarification_answers]
    if state.journal_access_allowed:
        values.extend(row["text"] for rows in state.journal_matches.values() for row in rows)
    return [value for value in values if value.strip()]


def reflection_problems(draft, state):
    if draft is None:
        return ["A reflection is missing."]
    issues = []
    anchor = normalized(draft.dream_anchor)
    if not anchor or anchor not in normalized(state.dream_text):
        issues.append("Use a verbatim dream detail as dream_anchor; the supplied quote is absent.")
    elif len(words(anchor)) < min(3, len(words(state.dream_text))):
        issues.append("Anchor the reading to a specific dream moment, not a single symbol.")
    supplied = personal_inputs(state)
    if draft.personal_anchor and not any(normalized(draft.personal_anchor) in normalized(value) for value in supplied):
        issues.append("personal_anchor is absent from the user's supplied context; do not invent personal facts.")
    if not draft.best_supported.strip():
        issues.append("Write a personal reflection or explicitly leave the meaning open.")
    if len(words(draft.best_supported)) > 80 or len(words(draft.why_this_fits)) > 35:
        issues.append("Keep the reflection within 80 words and its public explanation within 35 words.")
    if not draft.why_this_fits.strip():
        issues.append("Explain HOW the detail supports a tentative meaning in why_this_fits.")
    sources = [source.text for source in state.retrieved_sources]
    if copied_fraction(draft.best_supported, sources) >= .35 or copied_fraction(draft.why_this_fits, sources) >= .5:
        issues.append("The reflection mostly copies a retrieved passage; use research as background, not as the person's meaning.")
    raw = [state.dream_text, *supplied]
    if copied_fraction(draft.best_supported, raw) >= .6:
        issues.append("The reflection mostly retells the input; explain a connection or explicitly leave the meaning open.")
    if draft.reading_status == "tentative":
        novel = content(draft.best_supported + " " + draft.why_this_fits) - content(" ".join(raw))
        if len(novel) < 3:
            issues.append("The reflection mostly retells the input; explain a possible emotional or situational connection.")
        if draft.why_this_fits.strip() and (len(content(draft.why_this_fits) - content(" ".join(raw))) < 2
                                          or copied_fraction(draft.why_this_fits, raw) >= .7):
            issues.append("why_this_fits repeats the facts without explaining the connection.")
        anchor_terms = content(draft.dream_anchor)
        if len(content(draft.best_supported + " " + draft.why_this_fits) & anchor_terms) < min(2, len(anchor_terms)):
            issues.append("The displayed explanation must discuss the anchored dream detail.")
        if not ({"you", "your"} & set(words(draft.best_supported))):
            issues.append("Address the person directly rather than writing an abstract report.")
    return issues


def open_reflection(state):
    """A failed rewrite must not turn a repeated description into an approved interpretation."""
    anchor = " ".join(state.dream_text.split()[:18])
    return FinalInterpretation(
        dream_anchor=anchor, personal_anchor=None, reading_status="insufficient_support",
        why_this_fits="The available details did not support a useful personal explanation in this exploration.",
        dream_summary=state.dream_text, main_themes=[], waking_connections=[], journal_patterns=[],
        best_supported="I can’t offer a useful interpretation from this exploration yet. The meaning of your dream remains open.",
        alternatives=[], uncertainty="A familiar theme or a research finding cannot establish what this dream means to you.")
