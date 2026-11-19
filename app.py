"""Run with: streamlit run app.py. Production mode always uses Gemini."""
import os
from uuid import uuid4
import streamlit as st
from dreamscape.agents import Agents
from dreamscape.config import Settings
from dreamscape.database import Journals
from dreamscape.rag import KnowledgeBase
from dreamscape.runtime import safe_error
from dreamscape.state import DreamState
from dreamscape.workflow import InvestigationSession

st.set_page_config(page_title="DreamScape AI", page_icon="🌙", layout="wide")
st.title("DreamScape AI")
st.caption("Three collaborating agents · local research retrieval · cautious personal reflection")
st.info("Dream interpretations are possibilities, not diagnoses, predictions, or established symbol meanings.")
settings = Settings.from_env()
profile = st.sidebar.text_input("Local journal profile", "student-local", max_chars=60)
st.sidebar.caption("Local profiles organize journals; they are not authentication. Use on your own trusted computer.")
st.sidebar.write("Model:", settings.model)
if "session" not in st.session_state or st.session_state.get("profile") != profile:
    journals = Journals(settings.data_dir / "journals.sqlite3")
    # No encoder/model download until actual retrieval; no API call at startup.
    kb = KnowledgeBase(settings)
    st.session_state.session = InvestigationSession(Agents(settings, journals, kb), profile)
    st.session_state.profile = profile
    st.session_state.pop("thread", None)
session = st.session_state.session
journals = Journals(settings.data_dir / "journals.sqlite3")
if not os.getenv("GOOGLE_API_KEY"):
    st.warning("GOOGLE_API_KEY is missing. Configure your local .env before analyzing. Journals remain available.")

submit_tab, analysis_tab, journal_tab, debug_tab = st.tabs(["Dream submission", "Analysis", "Journals", "Developer logs"])

def progress(update):
    names = [k for k in update if k != "__interrupt__"]
    stage.write("Completed: " + ", ".join(names) if names else "Waiting for clarification")

with submit_tab:
    st.write("Your dream, daily context and relevant authorized journal excerpts are sent to Google's Gemini Developer API. "
             "Free-tier data may be used to improve Google products under applicable terms. Avoid sensitive details. "
             "Message contents also appear in this app's local console and developer view. Saving journals is optional.")
    st.link_button("Review Gemini data terms", "https://ai.google.dev/gemini-api/terms")
    with st.form("dream"):
        dream = st.text_area("Describe your dream", max_chars=8000, height=140)
        daily = st.text_area("Recent waking-life experiences", max_chars=5000)
        mood = st.text_input("Recent mood", max_chars=200)
        emotions = st.text_input("Emotions you remember in the dream", max_chars=300)
        permission = st.checkbox("Allow the agents to search this profile's journal history")
        consent = st.checkbox("I understand the Gemini data notice and local execution logging")
        save = st.checkbox("Save this dream and daily context to my local journals")
        submitted = st.form_submit_button("Analyze dream")
    stage = st.empty()
    if submitted:
        if not consent or len(dream.strip()) < 5:
            st.error("A dream of at least five characters and acknowledgement of the data notice are required.")
        elif not os.getenv("GOOGLE_API_KEY"):
            st.error("Set GOOGLE_API_KEY in .env and restart Streamlit.")
        else:
            thread = str(uuid4())
            try:
                state = DreamState(session_id=thread, user_id=profile, dream_text=dream.strip(),
                                   daily_life_context=daily, reported_mood=mood, dream_emotions=emotions,
                                   journal_access_allowed=permission)
                st.session_state.thread = thread
                with st.spinner("Agents are investigating, retrieving research, and evaluating…"):
                    session.start(state, progress)
                if save:
                    journals.add(profile, "dream", dream, emotions)
                    if daily.strip():
                        journals.add(profile, "daily", daily, mood)
                st.rerun()
            except Exception as exc:
                st.error(safe_error(exc))

snapshot = session.graph.get_state(session.config(st.session_state.thread)) if st.session_state.get("thread") else None
values = snapshot.values if snapshot else {}
with analysis_tab:
    if not values:
        st.write("Submit a dream to begin.")
    else:
        state = DreamState.model_validate(values)
        st.write("Status:", state.execution_status)
        st.caption(f"Gemini attempts: {state.model_calls} · successful tools: {state.tool_successes}/{state.tool_calls} · execution: {state.elapsed_seconds:.1f}s")
        if state.error:
            st.error(state.error)
        if state.investigation:
            with st.expander("Investigator findings and dream–life connections", expanded=True):
                st.json(state.investigation.model_dump())
                if state.recurring_patterns:
                    st.json(state.recurring_patterns)
        if state.research:
            with st.expander("Research hypotheses and revisions"):
                st.json(state.research.model_dump())
        interrupted = any(task.interrupts for task in snapshot.tasks)
        if interrupted:
            st.subheader("One clarification")
            st.write(state.follow_up_question)
            with st.form("clarification"):
                answer = st.text_area("Your reply (you may decline to share)", max_chars=3000)
                resume = st.form_submit_button("Continue this investigation")
            if resume:
                try:
                    with st.spinner("Continuing the saved investigation…"):
                        session.resume(state.session_id, answer)
                    st.rerun()
                except Exception as exc:
                    st.error(safe_error(exc))
        if state.final_explanation:
            st.markdown(state.final_explanation)
        if state.evaluation and state.execution_status == "finished":
            cited = set(state.evaluation.supporting_source_ids)
            if cited:
                st.subheader("Reviewed sources")
                seen = set()
                for source in state.retrieved_sources:
                    if source.source_id in cited and source.source_id not in seen:
                        st.link_button(f"{source.source_id}: {source.title} ({source.category})", source.url)
                        seen.add(source.source_id)
        with st.expander("Actual retrieved passages"):
            for source in state.retrieved_sources:
                st.write(f"{source.chunk_id} · {source.category} · cosine distance {source.distance:.3f}")
                st.write(source.text)
                st.caption(source.title + " — " + source.author)

with journal_tab:
    st.write("Stored locally in SQLite. Journal access for analysis requires the submission checkbox.")
    with st.form("add_journal"):
        kind = st.selectbox("Entry type", ["dream", "daily"])
        entry = st.text_area("Journal text", max_chars=8000)
        feeling = st.text_input("Reported emotion / mood", max_chars=300)
        tags = st.text_input("Descriptive tags, separated by commas")
        entry_date = st.date_input("Entry date")
        add = st.form_submit_button("Save entry")
    if add:
        try:
            journals.add(profile, kind, entry, feeling, [t.strip() for t in tags.split(",") if t.strip()], entry_date.isoformat())
            st.success("Saved locally.")
        except ValueError as exc:
            st.error(str(exc))
    for kind in ("dream", "daily"):
        st.subheader(kind.capitalize() + " journal")
        for row in journals.list(profile, kind):
            with st.expander(f'{row["entry_date"]} · {row["text"][:65]}'):
                st.write(row["text"]); st.caption(row["mood"])
                if st.button("Delete entry", key=f'delete-{row["id"]}'):
                    journals.delete(profile, row["id"]); st.rerun()

with debug_tab:
    st.caption("Actual runtime events; contents may include personal text. Nothing is exported automatically.")
    if values:
        st.write("Thread:", st.session_state.thread)
        st.json({"checkpoint": snapshot.config["configurable"], "pending_nodes": list(snapshot.next),
                 "checkpoint_count": sum(1 for _ in session.graph.get_state_history(session.config(st.session_state.thread)))})
        with st.expander("Inspect saved state changes"):
            checkpoints = [s for s in session.graph.get_state_history(session.config(st.session_state.thread))
                           if s.values.get("dream_text")]
            selected = st.selectbox("Saved checkpoint", range(len(checkpoints)),
                                    format_func=lambda n: f'{n}: {checkpoints[n].config["configurable"]["checkpoint_id"]}')
            saved = checkpoints[selected]
            st.write("Next nodes at this checkpoint:", list(saved.next))
            st.json(DreamState.model_validate(saved.values).model_dump(mode="json", exclude={"messages", "agent_trace"}))
        st.code(session.graph.get_graph().draw_mermaid(), language="mermaid")
        for event in values.get("agent_trace", []):
            label = " · ".join(str(event.get(k, "")) for k in ("agent", "event", "class", "kind"))
            with st.expander(label):
                st.json(event)
        with st.expander("Pydantic state (messages shown separately above)"):
            st.json(DreamState.model_validate(values).model_dump(mode="json", exclude={"messages", "agent_trace"}))
