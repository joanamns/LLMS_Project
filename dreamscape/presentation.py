"""One validated reflection document for the chat, CLI and Markdown download."""
from dataclasses import dataclass
import re
from urllib.parse import quote, urlsplit

from .reflection import content, quote_in, reviewed_citations, waking_inputs
from .runtime import redact_text


CATEGORIES = {"scientific": "Scientific research", "historical": "Historical perspective",
              "project_guidance": "Project safety guidance"}
EMOTIONS = "Your emotional landscape"
EVIDENCE = "What the evidence supports"
LINK_SAFE = ":/?#[]@!$&'*+,;=%-._~"


def plain_markdown(text):
    """Keep untrusted field values as text in the Markdown structure we create."""
    return re.sub(r"([\\`*_{}\[\]<>()#+.!|~:-])", r"\\\1", " ".join(redact_text(text).split()))


def bullets(items):
    return "\n".join(f"- {plain_markdown(item)}" for item in items if item.strip())


def blockquote(text):
    return f"> {plain_markdown(text)}"


@dataclass(frozen=True)
class ReflectionDocument:
    opening: str
    sections: tuple[tuple[str, str], ...]
    reported_emotions: str = ""
    source_links: tuple[tuple[str, str], ...] = ()

    def markdown(self):
        parts = [self.opening]
        for heading, text in self.sections:
            if heading == EMOTIONS and self.reported_emotions:
                text = f"**Reported feelings:** {self.reported_emotions}\n\n{text}"
            parts.append(f"### {heading}\n\n{text}")
            if heading == EVIDENCE and self.source_links:
                parts.append("\n".join(
                    f"- [{plain_markdown(label)}](<{quote(url, safe=LINK_SAFE)}>)"
                    for label, url in self.source_links
                ))
        return "\n\n".join(parts)


def source_link(source):
    url = source.url
    try:
        parsed = urlsplit(url)
        if (parsed.scheme in {"http", "https"} and parsed.hostname and parsed.username is None and parsed.password is None
                and redact_text(url) == url):
            return redact_text(f"{source.source_id} · {source.title} ({CATEGORIES[source.category]})"), url
    except ValueError:
        pass  # Malformed metadata cannot become a clickable URL.
    return None


def evidence_section(evaluation, state):
    sources = {source.source_id: source for source in state.retrieved_sources}
    applications = {(item.source_id, item.reviewed_claim): item for item in evaluation.interpretation.research_connections}
    observations, references, links, seen = [], [], {}, set()
    citations = reviewed_citations(evaluation, state.retrieved_sources)
    citations.sort(key=lambda pair: pair[0] != evaluation.preferred_hypothesis_id)
    for hypothesis_id, citation in citations:
        source = sources[citation.source_id]
        marker = (citation.source_id, citation.claim)
        first_application = hypothesis_id == evaluation.preferred_hypothesis_id and marker in applications
        if marker in seen:
            continue
        label = f"**{CATEGORIES[source.category]} · {plain_markdown(source.source_id)}**"
        observation = plain_markdown(citation.claim)
        if first_application:
            application = applications.pop(marker)
            observations.append("\n\n".join((label, observation,
                "**Possible connection.** " + plain_markdown(application.personal_application),
                "**Limit.** " + plain_markdown(application.limitation))))
        else:
            references.append(f"- {label} · {observation}")
        seen.add(marker)
        if link := source_link(source):
            links[source.source_id] = link
    if references:
        observations.append("**Reviewed references**\n\n" + "\n".join(references))
    return "\n\n".join(observations), tuple(links.values())


def build_reflection(evaluation, state):
    draft = evaluation.interpretation
    title = plain_markdown(draft.reflection_title or "Your reflection") or "Your reflection"
    opening = [f"## {title}", plain_markdown(draft.reflection_subtitle or ""),
               "### What your dream may be expressing", plain_markdown(draft.best_supported),
               plain_markdown(draft.why_this_fits) if draft.reading_status == "tentative" else ""]
    elements = "\n\n".join(
        f"**{plain_markdown(item.element)}**\n\n{blockquote(item.dream_detail)}\n\n"
        f"{plain_markdown(item.possible_meaning)} {plain_markdown(item.why_it_fits)}"
        for item in draft.dream_element_insights
    )
    waking = bullets(draft.waking_connections)
    if draft.personal_anchor and any(quote_in(draft.personal_anchor, text) for text in waking_inputs(state)):
        waking = "\n\n".join(part for part in (blockquote(draft.personal_anchor), waking) if part)
    alternatives = "\n\n".join(
        f"{blockquote(item.dream_detail)}\n\n{plain_markdown(item.reading)} {plain_markdown(item.distinction)}"
        for item in draft.alternative_readings
    ) or bullets(draft.alternatives)
    evidence, links = evidence_section(evaluation, state)
    recurring = []
    if state.journal_access_allowed and draft.reading_status == "tentative":
        patterns = state.recurring_patterns
        relevant_words = content(" ".join([draft.best_supported, draft.why_this_fits, *draft.journal_patterns]))
        recurring = [f'"{item["term"]}" appears in {item["count"]} of {patterns.get("entry_count", 0)} saved dream entries.'
                     for item in patterns.get("patterns", [])
                     if item["count"] > 1 and content(item["term"]) and content(item["term"]) <= relevant_words]
    sections = (("Understanding your dream elements", elements), (EMOTIONS, plain_markdown(draft.emotional_insight or "")),
                ("Connection to your waking life", waking), ("Another possible perspective", alternatives),
                (EVIDENCE, evidence or "The investigation found no research sources that adequately supported its interpretations."),
                ("Recurring journal patterns", bullets(recurring)), ("Dream summary", plain_markdown(draft.dream_summary)),
                ("Main themes", bullets(draft.main_themes)), ("Uncertainty and limitations", plain_markdown(draft.uncertainty)),
                ("A moment for reflection", plain_markdown(draft.reflective_question or "")))
    return ReflectionDocument("\n\n".join(filter(None, opening)), tuple((heading, text) for heading, text in sections if text),
                              plain_markdown(state.dream_emotions) if draft.emotional_insight else "", links)
