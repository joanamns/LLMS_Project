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


def waking_inputs(state):
    values = [state.daily_life_context, state.reported_mood,
              *(answer for answer in state.clarification_answers
                if normalized(answer) != "i prefer not to provide additional information.")]
    if state.journal_access_allowed:
        values.extend(row["text"] for row in state.journal_matches.get("daily", []))
    return [value for value in values if value.strip()]


def reviewed_citations(evaluation, sources):
    """Use only the supported observation already accepted by the Evaluator's evidence gate."""
    return [(assessment.hypothesis_id, citation) for assessment in evaluation.hypothesis_evaluations
            for citation in assessment.citation_evidence
            if citation.supports_claim and citation.source_id in evaluation.supporting_source_ids
            and citation.supporting_passage.strip() and any(
                source.source_id == citation.source_id and citation.supporting_passage in source.text for source in sources)]


def reviewed_alternatives(evaluation, research):
    if not research:
        return {}
    assessed = {item.hypothesis_id for item in evaluation.hypothesis_evaluations if item.criteria.dream_consistency > 0}
    return {h.hypothesis_id: h for h in research.hypotheses
            if h.hypothesis_id in assessed and h.hypothesis_id != evaluation.preferred_hypothesis_id}


def quote_in(quote, text):
    excerpt = " ".join(quote.split())
    return bool(excerpt) and excerpt in " ".join(text.split())


def extended_problems(draft, state, evaluation):
    issues = []
    expanded = (draft.reflection_title or draft.reflection_subtitle or draft.dream_element_insights
                or draft.emotional_insight or draft.alternative_readings or draft.research_connections)
    if not expanded:
        return issues  # Legacy structured reflections keep their original contract.
    if draft.alternatives:
        issues.append("Use only ID-linked alternative_readings in an expanded reflection.")
    if draft.reading_status == "insufficient_support" and (
        draft.dream_element_insights or draft.emotional_insight or draft.alternative_readings or draft.research_connections
    ):
        issues.append("Leave interpretive additions empty when support is insufficient.")
    if any(text.strip() for text in draft.waking_connections) and not (
        draft.personal_anchor and any(quote_in(draft.personal_anchor, value) for value in waking_inputs(state))
    ):
        issues.append("Ground waking-life connections in an exact waking-life anchor, or omit them.")
    if draft.emotional_insight and (
        not state.dream_emotions.strip() or not (content(draft.emotional_insight) & content(state.dream_emotions))
    ):
        issues.append("Ground emotional_insight in an actually reported dream feeling or omit the section.")
    elements = draft.dream_element_insights
    alternatives = draft.alternative_readings
    if any(not quote_in(item.dream_detail, state.dream_text) for item in [*elements, *alternatives]):
        issues.append("Every quoted dream detail in the expanded reflection must be verbatim.")
    candidates = reviewed_alternatives(evaluation, state.research) if evaluation else {}
    alternative_ids = [item.hypothesis_id for item in alternatives]
    if len(set(alternative_ids)) != len(alternative_ids) or any(
        (h := candidates.get(item.hypothesis_id)) is None or not any(
            quote_in(anchor, item.dream_detail) and bool(content(anchor))
            or quote_in(item.dream_detail, anchor) for anchor in h.dream_support
        ) for item in alternatives
    ):
        issues.append("Every alternative must be distinct, currently assessed, and anchored to its own dream evidence.")
    reviewed_pairs = {(citation.source_id, citation.claim)
                      for hypothesis_id, citation in reviewed_citations(evaluation, state.retrieved_sources)
                      if hypothesis_id == evaluation.preferred_hypothesis_id} if evaluation else set()
    connection_pairs = [(item.source_id, item.reviewed_claim) for item in draft.research_connections]
    if len(set(connection_pairs)) != len(connection_pairs) or set(connection_pairs) - reviewed_pairs:
        issues.append("Research applications must match distinct reviewed source and claim pairs for the preferred hypothesis.")
    mandatory_text = [*(item.element for item in elements), *(item.possible_meaning for item in elements),
                      *(item.why_it_fits for item in elements), *(item.reading for item in alternatives),
                      *(item.distinction for item in alternatives), *(item.personal_application for item in draft.research_connections),
                      *(item.limitation for item in draft.research_connections)]
    if any(not text.strip() for text in mandatory_text):
        issues.append("Supply meaningful text in completed sections or omit the section.")
    prose = [*mandatory_text, *draft.waking_connections]
    if draft.emotional_insight:
        prose.append(draft.emotional_insight)
    if sum(len(words(text)) for text in prose) > 320:
        issues.append("Keep the additional interpretation sections within 320 words.")
    seen = {normalized(draft.best_supported), normalized(draft.why_this_fits)}
    sources = [source.text for source in state.retrieved_sources]
    for text in prose:
        if len(words(text)) >= 6 and (normalized(text) in seen or copied_fraction(text, sources) >= .5):
            issues.append("Expanded sections must add explanation without repeating or copying passages.")
            break
        seen.add(normalized(text))
    return issues


def reflection_problems(draft, state, evaluation=None):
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
    return issues + extended_problems(draft, state, evaluation)


def open_reflection(state):
    """A failed rewrite must not turn a repeated description into an approved interpretation."""
    anchor = " ".join(state.dream_text.split()[:18])
    return FinalInterpretation(
        dream_anchor=anchor, personal_anchor=None, reading_status="insufficient_support",
        why_this_fits="The available details did not support a useful personal explanation in this exploration.",
        dream_summary=state.dream_text, main_themes=[], waking_connections=[], journal_patterns=[],
        best_supported="I can’t offer a useful interpretation from this exploration yet. The meaning of your dream remains open.",
        alternatives=[], uncertainty="A familiar theme or a research finding cannot establish what this dream means to you.")
