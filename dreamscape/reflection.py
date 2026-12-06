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


DECLINED = "i prefer not to provide additional information."


def answered(state):
    """Substantive follow-up answers; a declined question adds nothing."""
    return [answer for answer in state.clarification_answers if answer.strip() and normalized(answer) != DECLINED]


def dream_texts(state):
    """The dream report plus follow-up answers, where a person often adds dream details they left out."""
    return [state.dream_text, *answered(state)]


def in_dream(quote, state):
    return any(quote_in(quote, text) for text in dream_texts(state))


def reported_feelings(state):
    """Feelings from the intake field and from follow-up answers."""
    return " ".join(value for value in [state.dream_emotions, *answered(state)] if value.strip())


def stems(value):
    """Content words cut to a five-letter stem, so 'relief' matches 'relieved' and 'panic' matches 'panicked'."""
    return {word[:5] for word in content(value)}


def names_a_reported_feeling(text, state):
    return bool(stems(text) & stems(reported_feelings(state)))


def waking_inputs(state):
    values = [state.daily_life_context, state.reported_mood, *answered(state)]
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
    """The same words in the same order; case, punctuation and quote marks may differ."""
    excerpt, original = words(quote), words(text)
    size = len(excerpt)
    return bool(size) and any(original[i:i + size] == excerpt for i in range(len(original) - size + 1))


def is_expanded(draft):
    return bool(draft.reflection_title or draft.reflection_subtitle or draft.dream_element_insights
                or draft.emotional_insight or draft.alternative_readings or draft.research_connections)


def tidy(draft):
    """In an expanded reflection the reviewed, ID-linked alternative_readings supersede the
    unreviewed legacy list, which the schema still requires; drop it instead of rejecting the draft."""
    if is_expanded(draft) and draft.alternatives:
        return draft.model_copy(update={"alternatives": []})
    return draft


CORE_TEXT = ("dream_anchor", "why_this_fits", "best_supported", "uncertainty", "dream_summary")
ANCHOR_OVERLAP_ISSUE = "The displayed explanation must discuss the anchored dream detail."


def anchor_overlap(draft):
    eligible = content(draft.dream_anchor)
    used = eligible & content(draft.best_supported + " " + draft.why_this_fits)
    return eligible, used, min(2, len(eligible))


def rewrite_guidance(draft, state, issues):
    guidance = {"required_corrections": issues}
    if any("80 words" in issue for issue in issues):
        guidance["word_limits"] = {"best_supported": 80, "why_this_fits": 35}
    if any("copies" in issue or "retells" in issue or "repeats the facts" in issue for issue in issues):
        guidance["explanation"] = "Explain one relationship between the dream event and the reviewed reading in fresh words. Keep quotes in anchor fields."
    if ANCHOR_OVERLAP_ISSUE in issues or any("dream_anchor" in issue or "specific dream moment" in issue for issue in issues):
        eligible, used, minimum = anchor_overlap(draft)
        guidance["anchor"] = {
            "selected_quote": draft.dream_anchor,
            "quote_found": in_dream(draft.dream_anchor, state),
            "eligible_content_words": sorted(eligible),
            "used_content_words": sorted(used),
            "minimum_distinct_words": minimum,
            "instruction": ("Keep the valid concrete quote, or replace an invalid or too-short quote with an actual dream event. "
                            "Use the required distinct words in their exact forms in the central reading or explanation, "
                            "and explain how the event supports the reviewed hypothesis. Do not paste the quote as the explanation."),
        }
    return guidance


def keep_core(revised, draft, state=None):
    """Preserve grounded quotes and carry forward blank core fields before revalidation."""
    update = {name: getattr(draft, name) for name in CORE_TEXT
              if not getattr(revised, name).strip() and getattr(draft, name).strip()}
    if state is not None:
        if in_dream(draft.dream_anchor, state) and len(words(draft.dream_anchor)) >= min(3, len(words(state.dream_text))):
            update["dream_anchor"] = draft.dream_anchor
        if draft.personal_anchor and any(quote_in(draft.personal_anchor, value) for value in personal_inputs(state)):
            update["personal_anchor"] = draft.personal_anchor
    return revised.model_copy(update=update) if update else revised


def _anchored_alternative(item, hypothesis):
    return any(quote_in(anchor, item.dream_detail) and bool(content(anchor)) or quote_in(item.dream_detail, anchor)
               for anchor in hypothesis.dream_support)


def _prose_words(draft):
    texts = [*(t for i in draft.dream_element_insights for t in (i.element, i.possible_meaning, i.why_it_fits)),
             *(t for i in draft.alternative_readings for t in (i.reading, i.distinction)),
             *(t for i in draft.research_connections for t in (i.personal_application, i.limitation)),
             *draft.waking_connections, draft.emotional_insight or ""]
    return sum(len(words(text)) for text in texts)


def salvage(draft, state, evaluation):
    """Remove only the optional sections that fail review. The core reading (anchors, best_supported,
    why_this_fits) is never edited, so the result must still pass every core check on its own."""
    candidates = reviewed_alternatives(evaluation, state.research) if evaluation else {}
    reviewed_pairs = {(citation.source_id, citation.claim)
                      for hypothesis_id, citation in reviewed_citations(evaluation, state.retrieved_sources)
                      if hypothesis_id == evaluation.preferred_hypothesis_id} if evaluation else set()
    elements = [item for item in draft.dream_element_insights
                if in_dream(item.dream_detail, state)
                and all(text.strip() for text in (item.element, item.possible_meaning, item.why_it_fits))]
    alternatives, seen = [], set()
    for item in draft.alternative_readings:
        hypothesis = candidates.get(item.hypothesis_id)
        if (item.hypothesis_id not in seen and hypothesis is not None and in_dream(item.dream_detail, state)
                and _anchored_alternative(item, hypothesis) and item.reading.strip() and item.distinction.strip()):
            alternatives.append(item)
            seen.add(item.hypothesis_id)
    connections, pairs = [], set()
    for item in draft.research_connections:
        pair = (item.source_id, item.reviewed_claim)
        if pair in reviewed_pairs and pair not in pairs and item.personal_application.strip() and item.limitation.strip():
            connections.append(item)
            pairs.add(pair)
    emotional = draft.emotional_insight
    if emotional and not names_a_reported_feeling(emotional, state):
        emotional = None
    waking = list(draft.waking_connections)
    if not (draft.personal_anchor and any(quote_in(draft.personal_anchor, value) for value in waking_inputs(state))):
        waking = []
    if draft.reading_status == "insufficient_support":
        elements, alternatives, connections, emotional = [], [], [], None
    cleaned = draft.model_copy(update={"dream_element_insights": elements, "alternative_readings": alternatives,
                                       "research_connections": connections, "emotional_insight": emotional,
                                       "waking_connections": waking})
    # Keep within the length limit by dropping the least central additions first.
    for name in ("research_connections", "alternative_readings", "dream_element_insights"):
        while _prose_words(cleaned) > 320 and getattr(cleaned, name):
            cleaned = cleaned.model_copy(update={name: getattr(cleaned, name)[:-1]})
    if extended_problems(tidy(cleaned), state, evaluation):
        # Repetition or copying that cannot be traced to one item: keep only the core reading.
        cleaned = cleaned.model_copy(update={"dream_element_insights": [], "alternative_readings": [],
                                             "research_connections": [], "emotional_insight": None,
                                             "waking_connections": []})
    cleaned = tidy(cleaned)
    dropped = [name for name in ("dream_element_insights", "alternative_readings", "research_connections",
                                 "emotional_insight", "waking_connections", "alternatives")
               if getattr(cleaned, name) != getattr(draft, name)]
    return cleaned, dropped


def extended_problems(draft, state, evaluation):
    issues = []
    if not is_expanded(draft):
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
        not names_a_reported_feeling(draft.emotional_insight, state)
    ):
        issues.append("Ground emotional_insight in an actually reported dream feeling or omit the section.")
    elements = draft.dream_element_insights
    alternatives = draft.alternative_readings
    if any(not in_dream(item.dream_detail, state) for item in [*elements, *alternatives]):
        issues.append("Every quoted dream detail in the expanded reflection must be verbatim.")
    candidates = reviewed_alternatives(evaluation, state.research) if evaluation else {}
    alternative_ids = [item.hypothesis_id for item in alternatives]
    if len(set(alternative_ids)) != len(alternative_ids) or any(
        (h := candidates.get(item.hypothesis_id)) is None or not _anchored_alternative(item, h) for item in alternatives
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
    anchor = draft.dream_anchor
    if not in_dream(anchor, state):
        issues.append("Use a verbatim dream detail as dream_anchor; the supplied quote is absent.")
    elif len(words(anchor)) < min(3, len(words(state.dream_text))):
        issues.append("Anchor the reading to a specific dream moment, not a single symbol.")
    supplied = personal_inputs(state)
    if draft.personal_anchor and not any(quote_in(draft.personal_anchor, value) for value in supplied):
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
        _, used, minimum = anchor_overlap(draft)
        if len(used) < minimum:
            issues.append(ANCHOR_OVERLAP_ISSUE)
        if not ({"you", "your"} & set(words(draft.best_supported))):
            issues.append("Address the person directly rather than writing an abstract report.")
    return issues + extended_problems(draft, state, evaluation)


def sparse_reasons(state, evaluation, settings):
    """Deterministic signs that a dream report or its personal context is too thin to interpret."""
    reasons = []
    if settings.min_dream_words and len(words(state.dream_text)) < settings.min_dream_words:
        reasons.append(f"The dream report has fewer than {settings.min_dream_words} words.")
    assessments = {item.hypothesis_id: item for item in evaluation.hypothesis_evaluations}
    preferred = assessments.get(evaluation.preferred_hypothesis_id) or max(
        assessments.values(), key=lambda item: item.criteria.personal_consistency, default=None)
    if (settings.min_personal_consistency and preferred is not None
            and preferred.criteria.personal_consistency < settings.min_personal_consistency):
        reasons.append(f"Personal-context fit {preferred.criteria.personal_consistency:.2f} is below "
                       f"{settings.min_personal_consistency:.2f}.")
    return reasons


def has_personal_context(state):
    """Any supplied feeling, waking context or substantive clarification answer (declines excluded)."""
    return bool(state.dream_emotions.strip() or waking_inputs(state))


def answered_substantively(state, minimum=3):
    """The follow-up answer adds real material: dream details, feelings or waking events, not 'no' or 'idk'."""
    return len(content(" ".join(answered(state)))) >= minimum


def still_sparse(state, reasons):
    """After the follow-up question. A substantive answer lets the normal reading and its quality checks
    decide, even when it adds dream details and feelings but no waking events. Without one, a short dream
    is acceptable only if feelings or waking context were supplied at intake; a weak personal fit is not."""
    if answered_substantively(state):
        return []
    return [reason for reason in reasons
            if reason.startswith("Personal-context") or not has_personal_context(state)]


def sparse_request(state):
    wanted = []
    if len(words(state.dream_text)) < 12:
        wanted.append("any other details you remember from the dream")
    if not state.dream_emotions.strip():
        wanted.append("how the dream felt")
    if not state.daily_life_context.strip():
        wanted.append("anything happening in your waking life that might relate to it")
    if not wanted:
        wanted.append("what this dream brings to mind for you personally")
    return "The report is too brief for a personal reading. Ask for " + "; ".join(wanted) + "."


def sparse_reflection(state):
    """An honest ending when, even after the follow-up question, there is too little to interpret."""
    return FinalInterpretation(
        dream_anchor=" ".join(state.dream_text.split()[:18]), personal_anchor=None,
        reading_status="insufficient_support",
        why_this_fits="A personal reading needs more of the dream's details or how it connects to your waking life.",
        dream_summary=state.dream_text, main_themes=[], waking_connections=[], journal_patterns=[],
        best_supported=("There isn’t enough here yet for a personal interpretation. Your dream report is very brief "
                        "and little personal context was shared, so any meaning would be a guess."),
        alternatives=[], uncertainty="With this little information, the meaning of your dream remains open.",
        reflective_question="If you remember more of the dream or what was happening around it, try again with those details.")


def open_reflection(state):
    """A failed rewrite must not turn a repeated description into an approved interpretation."""
    anchor = " ".join(state.dream_text.split()[:18])
    return FinalInterpretation(
        dream_anchor=anchor, personal_anchor=None, reading_status="insufficient_support",
        why_this_fits="Your dream and any details you shared remain available in the conversation.",
        dream_summary=state.dream_text, main_themes=[], waking_connections=[], journal_patterns=[],
        best_supported="HELMAK couldn’t produce a final explanation that passed its checks. The meaning of your dream remains open.",
        alternatives=[], uncertainty="A familiar theme or a research finding cannot establish what this dream means to you.")
