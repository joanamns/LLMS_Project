"""Small presentation components. Never render user or model text as raw HTML."""
from html import escape
from base64 import b64encode
from pathlib import Path
import streamlit as st
from .conversation import Phase, INTAKE
from .activity import TOOLS, counted
from .presentation import EMOTIONS, EVIDENCE
from .runtime import redact_text

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def final_reflection(document):
    with st.container(border=True):
        st.markdown(document.opening)
    for heading, body in document.sections:
        if heading == EMOTIONS and document.reported_emotions:
            st.markdown(f"### {heading}")
            st.badge(document.reported_emotions, color="violet")
            st.markdown(body)
        else:
            st.markdown(f"### {heading}\n\n{body}")
        if heading == EVIDENCE:
            for label, url in document.source_links:
                st.link_button(label, url)

MOON = """
<svg viewBox="0 0 320 270" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs><radialGradient id="a"><stop stop-color="#ac91e0" stop-opacity=".23"/><stop offset="1" stop-color="#ac91e0" stop-opacity="0"/></radialGradient>
<radialGradient id="m" cx=".28" cy=".23" r=".83"><stop stop-color="#f4e8fb"/><stop offset=".6" stop-color="#c9b2ed"/><stop offset="1" stop-color="#8c80c4"/></radialGradient></defs>
<circle cx="167" cy="131" r="128" fill="url(#a)"/>
<ellipse cx="167" cy="137" rx="143" ry="53" transform="rotate(-32 167 137)" fill="none" stroke="#8f81ad" stroke-opacity=".4"/>
<ellipse cx="167" cy="137" rx="119" ry="98" transform="rotate(-32 167 137)" fill="none" stroke="#9485b2" stroke-opacity=".2"/>
<circle cx="168" cy="128" r="73" fill="url(#m)"/>
<circle cx="152" cy="100" r="14" fill="#9f8dc5" opacity=".22"/><circle cx="127" cy="134" r="8" fill="#8d80b7" opacity=".18"/>
<circle cx="164" cy="161" r="19" fill="#a18ec9" opacity=".18"/><circle cx="184" cy="83" r="8" fill="#9581bc" opacity=".18"/>
<circle cx="218" cy="111" r="12" fill="#776b9f" opacity=".2"/><circle cx="198" cy="153" r="8" fill="#e8dcf7" opacity=".26"/>
<circle cx="56" cy="179" r="4" fill="#dac7f5"/><circle cx="271" cy="86" r="3" fill="#d0c6e9"/>
<path d="M57 59v14m-7-7h14M259 199v12m-6-6h12" stroke="#dac8f0" stroke-width="1.5"/>
<circle cx="102" cy="33" r="1.5" fill="#e3d8f2"/><circle cx="259" cy="43" r="1.5" fill="#e3d8f2"/><circle cx="217" cy="230" r="1.5" fill="#e3d8f2"/>
</svg>
"""


def apply_theme():
    st.html("<style>" + (ASSETS / "dreamscape.css").read_text(encoding="utf-8-sig") + "</style>")


def brand():
    st.html('<div class="brand"><span class="brand-moon" aria-hidden="true"></span><b>HELMAK</b></div>')


def sidebar_note():
    pass


def page_intro(label, title, subtitle):
    st.html(f'<div class="page-intro"><div class="eyebrow">{escape(label)}</div><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>')


def studio_header(conversation):
    moon = b64encode(MOON.encode()).decode()
    title = "What stayed with you?" if conversation.phase in INTAKE else "Your dream, explored."
    st.html(f'<div class="studio-title"><h1>{title}</h1><img alt="Illustrated moon" src="data:image/svg+xml;base64,{moon}"></div>')


def footer():
    pass


def safe(value):
    return escape(redact_text(str(value)))


def brief(value, limit=190):
    value = " ".join(redact_text(str(value)).split())
    return value if len(value) <= limit else value[:limit].rsplit(" ", 1)[0] + "…"


def agent_notes(activity, inputs=None):
    """Summaries of supplied context and actual outputs, never invented agent thoughts."""
    inputs = inputs or {}
    notes = {"Investigator": [], "Researcher": [], "Evaluator": []}
    investigation = activity.outputs.get("investigation")
    research = activity.outputs.get("research")
    evaluation = activity.outputs.get("evaluation")
    if investigation:
        dream, waking = investigation["dream_features"], investigation["waking_life_features"]
        details = dream["themes"] or dream["actions"] or dream["settings"]
        if details:
            notes["Investigator"].append(("Noticed", "; ".join(details[:3])))
        emotions = dream["reported_emotions"] or ([inputs["dream_emotions"]] if inputs.get("dream_emotions") else [])
        if emotions:
            notes["Investigator"].append(("Your reported feelings", "; ".join(emotions)))
        connections = investigation["connections"]
        context = waking["recent_events"] or waking["concerns"]
        if connections:
            notes["Investigator"].append(("Possible connection", connections[0]["description"]))
        elif context:
            notes["Investigator"].append(("Your waking context", "; ".join(context[:2])))
        if investigation["missing_context"]:
            notes["Investigator"].append(("Still missing", "; ".join(investigation["missing_context"])))
    elif inputs.get("dream_text"):
        notes["Investigator"].append(("Your dream", inputs["dream_text"]))
        if inputs.get("dream_emotions"):
            notes["Investigator"].append(("Your reported feelings", inputs["dream_emotions"]))
        if inputs.get("daily_life_context"):
            notes["Investigator"].append(("Your waking context", inputs["daily_life_context"]))
    searches = [t for t in activity.tools if t["agent"] == "Researcher" and t["name"] == "retrieve_dream_research"]
    if searches:
        notes["Researcher"].append(("Search query", searches[-1]["args"].get("query", "")))
    if research:
        for h in research["hypotheses"][:2]:
            label = "Previous reading" if activity.active == "Researcher" else "Possible reading"
            notes["Researcher"].append((f'{label} · {h["hypothesis_id"]}', h["explanation"]))
        if research["changes"]:
            notes["Researcher"].append(("Revised", "; ".join(research["changes"])))
        sources = dict.fromkeys(s["title"] for s in activity.outputs.get("retrieved_sources", []))
        if sources:
            notes["Researcher"].append(("Research used", "; ".join(list(sources)[:2])))
    if activity.active == "Evaluator":
        ids = [h["hypothesis_id"] for h in (research or {}).get("hypotheses", [])]
        notes["Evaluator"].append(("Reviewing", ", ".join(ids) + " against your dream, context and retrieved evidence."))
    if evaluation:
        action = activity.outputs.get("next_action", evaluation["next_action"])
        decision = {"FINISH": "Finish the reflection", "ASK_USER": "Ask for more context", "RESEARCH_AGAIN": "Request a research revision"}[action]
        feedback = next((e for e in reversed(activity.handoffs) if e["sender"] == "Evaluator"), None)
        if feedback and feedback["kind"] == "limit":
            decision = "Stopped at the analysis limit"
        notes["Evaluator"].append(("Previous decision" if activity.active == "Evaluator" else "Decision", decision))
        notes["Evaluator"].append(("Why", evaluation["reason"]))
        if feedback and feedback["detail"] != evaluation["reason"]:
            notes["Evaluator"].append((f'Sent to {feedback["recipient"]}', feedback["detail"]))
        quality = activity.outputs.get("reflection_quality")
        if quality:
            if quality["fallback_used"]:
                notes["Evaluator"].append(("Reflection check", "Meaning left open: a useful, grounded explanation was not available."))
            elif quality["rewrite_attempted"]:
                notes["Evaluator"].append(("Reflection check", "Rewritten once to address grounding or repetition issues."))
            else:
                notes["Evaluator"].append(("Reflection check", "Passed checks for quote grounding and obvious repetition. These checks do not prove the meaning."))
    for tool in reversed(activity.tools):
        if tool["status"] == "Running":
            args = tool["args"]
            values = args.get("terms") or args.get("source_ids") or []
            detail = args.get("query") or (", ".join(map(str, values)) if isinstance(values, list) else str(values))
            notes[tool["agent"]].insert(0, (TOOLS.get(tool["name"], tool["name"]), detail or "Running"))
            break
    return notes


def agent_board(activity, inputs=None):
    descriptions = {"Investigator": "Extract dream details + personal context",
                    "Researcher": "Search sources + build hypotheses",
                    "Evaluator": "Check evidence + choose the next step"}
    metrics = {"Investigator": "", "Researcher": "", "Evaluator": ""}
    investigation = activity.outputs.get("investigation")
    research = activity.outputs.get("research")
    evaluation = activity.outputs.get("evaluation")
    notes = agent_notes(activity, inputs)
    if investigation:
        metrics["Investigator"] = f'{len(investigation["connections"])} context connections'
    if research:
        metrics["Researcher"] = counted(len(research["hypotheses"]), "hypothesis", "hypotheses") + " · " + counted(len({s["source_id"] for s in activity.outputs.get("retrieved_sources", [])}), "source")
    if evaluation:
        metrics["Evaluator"] = counted(len(evaluation["hypothesis_evaluations"]), "hypothesis", "hypotheses") + " reviewed"
    cards = []
    for index, (name, description) in enumerate(descriptions.items(), 1):
        status = activity.statuses.get(name, "Waiting" if activity.outcome != "Ready" else "Ready")
        css = {"Working": "working", "Complete": "complete", "Stopped": "stopped"}.get(status, "ready")
        details = "".join(f'<div class="agent-note"><small>{safe(label)}</small><p>{safe(brief(value))}</p></div>' for label, value in notes[name])
        details = f'<div class="agent-notes">{details}</div>' if details else ""
        metric = f'<div class="agent-metric">{safe(metrics[name])}</div>' if metrics[name] else ""
        cards.append(f'<article class="agent-card {css}"><div class="agent-top"><span class="agent-number">0{index}</span><span class="agent-status"><i></i>{safe(status)}</span></div><h3>{name}</h3><p class="agent-job">{description}</p>{details}{metric}</article>')
    action = (f'{activity.active} · {activity.current_tool or "Processing"}' if activity.active else activity.outcome)
    transfer = "".join(f'<div class="live-transfer {safe(event["kind"])}"><small>{safe(event["sender"])} → {safe(event["recipient"])}</small><b>{safe(event["summary"])}</b><p>{safe(brief(event["detail"], 260))}</p></div>' for event in activity.handoffs[-3:])
    if transfer:
        transfer = '<div class="live-transfers" aria-label="Agent communication">' + transfer + '</div>'
    counts = f'<div class="flow-counts">{counted(len(activity.handoffs), "handoff")}<span>·</span>{counted(len(activity.tools), "tool call")}</div>' if activity.handoffs or activity.tools else ""
    st.html(f'<section class="agent-workspace" aria-label="Agent activity"><div class="flow-heading"><b>AGENT ACTIVITY</b><span role="status">{safe(action)}</span></div><div class="agent-flow">{"".join(cards)}</div>{transfer}{counts}</section>')


def text_items(label, values):
    if values:
        st.caption(label)
        for value in values:
            st.write(redact_text(str(value)))


def agent_details(activity):
    investigator, researcher, evaluator, handoffs = st.tabs(["Investigator", "Researcher", "Evaluator", "Handoffs"])
    with investigator:
        value = activity.outputs.get("investigation")
        if not value:
            st.caption("Waiting for the Investigator's output.")
        else:
            dream, waking = st.columns(2)
            with dream:
                st.markdown("**Dream details**")
                for key, label in [("themes", "Themes"), ("characters", "Characters"), ("settings", "Places"),
                                   ("actions", "Actions"), ("reported_emotions", "Reported emotions"),
                                   ("inferred_emotions", "Inferred emotions")]:
                    text_items(label, value["dream_features"].get(key, []))
            with waking:
                st.markdown("**Waking context**")
                for key, label in [("recent_events", "Recent events"), ("concerns", "Concerns"),
                                   ("upcoming_events", "Upcoming events"), ("themes", "Themes")]:
                    text_items(label, value["waking_life_features"].get(key, []))
            for connection in value["connections"]:
                with st.expander(redact_text(connection["description"])):
                    st.text(redact_text('Dream: ' + connection["dream_evidence"]))
                    st.text(redact_text('Waking life: ' + connection["waking_evidence"]))
            text_items("Missing context", value["missing_context"])
            text_items("Journal observations", value["journal_observations"])
    with researcher:
        text_items("Actual search queries", activity.outputs.get("research_queries", []))
        value = activity.outputs.get("research")
        if not value:
            st.caption("Waiting for the Researcher's output.")
        else:
            for hypothesis in value["hypotheses"]:
                with st.expander(redact_text(f'{hypothesis["hypothesis_id"]} · {hypothesis["perspective"]}'), expanded=True):
                    st.caption(redact_text(hypothesis["evidence_type"]))
                    st.write(redact_text(hypothesis["explanation"]))
                    text_items("Dream support", hypothesis["dream_support"])
                    text_items("Waking-life support", hypothesis["waking_support"])
                    text_items("Source IDs", hypothesis["source_ids"])
                    text_items("Assumptions", hypothesis["assumptions"])
                    text_items("Limitations", hypothesis["limitations"])
            text_items("Revision changes", value["changes"])
            with st.expander("Retrieved passages"):
                for source in activity.outputs.get("retrieved_sources", []):
                    st.caption(redact_text(f'{source["source_id"]} · {source["category"]}'))
                    st.text(redact_text(source["text"]))
    with evaluator:
        value = activity.outputs.get("evaluation")
        if not value:
            st.caption("Waiting for the Evaluator's output.")
        else:
            action = activity.outputs.get("next_action", value["next_action"])
            st.markdown("**Decision: " + {"FINISH": "Finish", "RESEARCH_AGAIN": "Request research revision", "ASK_USER": "Ask for context"}[action] + "**")
            st.write(redact_text(value["reason"]))
            if action != value["next_action"]:
                st.caption("The workflow adjusted the proposed decision after evidence or budget checks. See Handoffs.")
            for assessment in value["hypothesis_evaluations"]:
                with st.expander(redact_text('Review · ' + assessment["hypothesis_id"]), expanded=True):
                    st.write(redact_text(assessment["justification"]))
                    st.caption("Evaluator ratings · 0–1 rubric values, not probabilities")
                    st.dataframe({"Criterion": [k.replace("_", " ").capitalize() for k in assessment["criteria"]],
                                  "Rating": list(assessment["criteria"].values())}, hide_index=True)
                    for citation in assessment["citation_evidence"]:
                        st.text(redact_text(f'{citation["source_id"]}: {"Supported" if citation["supports_claim"] else "Unsupported"} · {citation["claim"]}'))
                        st.caption(redact_text(citation["justification"]))
    with handoffs:
        st.caption("Structured outputs and feedback shared through the graph state.")
        if not activity.handoffs:
            st.caption("Handoffs will appear when agents complete their steps.")
        for index, event in enumerate(activity.handoffs, 1):
            st.html(f'<div class="handoff-item {safe(event["kind"])}"><small>{index:02d} · {safe(event["sender"])} → {safe(event["recipient"])}</small><b>{safe(event["summary"])}</b><p>{safe(event["detail"])}</p></div>')
    if activity.tools:
        with st.expander(f'Tool activity · {len(activity.tools)} calls'):
            for tool in activity.tools:
                st.text(redact_text(f'{tool["agent"]} · {TOOLS.get(tool["name"], tool["name"])} · {tool["status"]}'))
                st.text(redact_text(str(tool["args"])))


def source_card(source):
    label = {"scientific": "Scientific research", "historical": "Historical perspective", "project_guidance": "Project guidance"}[source["category"]]
    st.html(f'<article class="library-card"><small>{escape(label)} · {escape(source["source_id"])}</small><h3>{escape(source["title"])}</h3><p>{escape(source["author"])}</p></article>')
