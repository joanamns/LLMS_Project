"""Run with: streamlit run app.py. Production mode always uses Gemini."""
import os
from urllib.parse import urlsplit

import streamlit as st

from dreamscape.agents import Agents
from dreamscape.config import Settings
from dreamscape.conversation import ChatMessage, Conversation, INPUT_SCHEMA, INTAKE, Phase, RunProgress
from dreamscape.database import Journals
from dreamscape.rag import KnowledgeBase
from dreamscape.runtime import ExecutionError, redact, redact_text, safe_error
from dreamscape.state import DreamState
from dreamscape.workflow import InvestigationSession


def display_progress(progress):
    with st.chat_message("assistant"):
        status = st.status(progress.label, state=progress.status, expanded=progress.status == "running")
        for event in progress.events:
            status.write(event)
    return status


def display_message(message):
    with st.chat_message(message.role):
        text = redact_text(message.text)
        if message.kind == "error":
            st.error(text)
        elif message.kind == "notice":
            st.info(text)
        elif message.kind == "result":
            st.markdown(text)
            if message.sources:
                st.markdown("### Research sources")
                for source in message.sources:
                    st.link_button(redact_text(f"{source.source_id} · {source.title} ({source.category})"),
                                   redact_text(source.url))
        else:
            st.text(text)


def reviewed_sources(state):
    # A budget stop may have an Evaluation object whose proposed findings were rejected.
    route = next((event for event in reversed(state.agent_trace) if event.get("event") == "route"), {})
    if not state.evaluation or route.get("effective_action") != "FINISH" or route.get("limit_reached"):
        return ()
    sources = {source.source_id: source for source in state.retrieved_sources
               if urlsplit(source.url).scheme in {"http", "https"}}
    ids = dict.fromkeys(state.evaluation.supporting_source_ids)
    return tuple(sources[source_id] for source_id in ids if source_id in sources)


def settle_run(conversation, snapshot, progress, journals):
    if not snapshot or not snapshot.values:
        raise ExecutionError("This investigation is no longer available in this browser session.")
    state = DreamState.model_validate(snapshot.values)
    if state.session_id != conversation.thread_id or state.user_id != conversation.profile:
        raise ExecutionError("This investigation is no longer available for this journal profile.")
    if state.error:
        raise ExecutionError(state.error)
    if any(task.interrupts for task in snapshot.tasks) and state.follow_up_question:
        if state.clarification_count not in conversation.displayed_questions:
            conversation.history.append(ChatMessage("assistant", state.follow_up_question))
            conversation.displayed_questions.add(state.clarification_count)
        progress.label = "Waiting for clarification"
        conversation.phase = Phase.AWAITING_CLARIFICATION
    elif state.execution_status == "finished" and state.final_explanation:
        conversation.history.append(ChatMessage("assistant", state.final_explanation, "result", reviewed_sources(state)))
        progress.label = "Investigation completed"
        conversation.phase = Phase.FINISHED
        if conversation.save_to_journal:
            try:
                journals.save_exploration(state)
            except Exception:
                conversation.history.append(ChatMessage(
                    "assistant", "The journal entries could not be saved. You can add them from Journals.", "notice"))
    else:
        raise ExecutionError("The investigation stopped before it could finish or request clarification.")
    progress.status = "complete"


def run_investigation(conversation, settings):
    # A rerun can interrupt rendering. Consume the action before executing it and inspect
    # any saved checkpoint on the next run instead of issuing the request a second time.
    with conversation.run_lock:
        if conversation.phase != Phase.ANALYZING:
            st.rerun()
        progress = conversation.history[-1]
        status = display_progress(progress)

        def on_progress(update):
            previous = len(progress.events)
            progress.record(update)
            for event in progress.events[previous:]:
                status.write(event)

        pending, conversation.pending = conversation.pending, None
        try:
            run_settings = conversation.session.settings if conversation.session else settings
            journals = Journals(run_settings.data_dir / "journals.sqlite3")
            if pending:
                if not conversation.acknowledged or not os.getenv("GOOGLE_API_KEY"):
                    raise ExecutionError("Acknowledge the data notice and configure GOOGLE_API_KEY before investigating.")
                action, answer = pending
                if action == "start":
                    state = DreamState(session_id=conversation.widget_id, user_id=conversation.profile,
                                       journal_access_allowed=conversation.journal_access_allowed, **conversation.inputs)
                    try:
                        kb = KnowledgeBase(settings)
                    except Exception as exc:
                        raise ExecutionError("The local research index could not be opened. Check its path and rebuild it if needed.") from exc
                    conversation.session = InvestigationSession(Agents(settings, journals, kb), conversation.profile)
                    conversation.thread_id = state.session_id
                    snapshot = conversation.session.start(state, on_progress)
                else:
                    saved = conversation.snapshot()
                    if not saved or not any(task.interrupts for task in saved.tasks):
                        raise ExecutionError("The saved investigation is missing or stale.")
                    snapshot = conversation.session.resume(conversation.thread_id, answer, on_progress)
            else:
                snapshot = conversation.snapshot()
            settle_run(conversation, snapshot, progress, journals)
        except Exception as exc:
            message = safe_error(exc)
            if "Research retrieval failed" in message or "local research index" in message:
                message += " Run `python -m dreamscape.cli index --rebuild` from the repository directory."
            conversation.history.append(ChatMessage("assistant", message, "error"))
            conversation.phase = Phase.ERROR
            progress.label, progress.status = "Investigation stopped", "error"
    st.rerun()


def consent_controls(conversation):
    st.write("Your dream and personal context are sent to Google’s Gemini Developer API. Authorized journal excerpts "
             "may also be sent. Free-tier data handling, including possible use to improve Google products, is subject "
             "to Google’s applicable terms. Personal information may appear in the local console and Developer logs. "
             "Avoid sharing sensitive details. Saving to your local journals is optional.")
    st.link_button("Review Gemini data terms", "https://ai.google.dev/gemini-api/terms")
    for field, label in (
        ("acknowledged", "I understand the Gemini data notice and local execution logging"),
        ("journal_access_allowed", "Allow the agents to search this profile’s existing journals"),
        ("save_to_journal", "Save this dream and waking-life context to my local journals"),
    ):
        checked = st.checkbox(label, value=getattr(conversation, field), key=f"{field}-{conversation.widget_id}")
        setattr(conversation, field, checked)
    if st.button("Start investigation", type="primary"):
        if not conversation.acknowledged:
            st.error("Acknowledge the data notice before starting the investigation.")
        elif os.getenv("GOOGLE_API_KEY"):
            conversation.queue("start")
            st.rerun()


def conversation_view(conversation, settings):
    if not os.getenv("GOOGLE_API_KEY"):
        st.warning("GOOGLE_API_KEY is missing. Configure your local .env before investigating. Journals remain available.")
    # The active status is rendered separately so streamed updates appear in its original position.
    for message in conversation.history[:-1] if conversation.phase == Phase.ANALYZING else conversation.history:
        if isinstance(message, RunProgress):
            display_progress(message)
        else:
            display_message(message)

    phase = conversation.phase
    if phase == Phase.READY_TO_ANALYZE:
        consent_controls(conversation)
    elif phase == Phase.ANALYZING:
        st.chat_input("Investigation in progress", disabled=True)
        run_investigation(conversation, settings)
    elif phase in INTAKE or phase == Phase.AWAITING_CLARIFICATION:
        if phase == Phase.AWAITING_CLARIFICATION:
            prompt, limit = "Reply to the clarification, or type skip", 3000
        else:
            prompt = "Describe your dream" if phase == Phase.COLLECT_DREAM else "Type a reply, or type skip"
            limit = INPUT_SCHEMA[INTAKE[phase][0]]["maxLength"]
        response = st.chat_input(prompt, max_chars=limit, key=f"{conversation.widget_id}-{phase.name}")
        if response is not None:
            if phase in INTAKE:
                error = conversation.collect(response)
                if error:
                    st.error(error)
                else:
                    st.rerun()
            elif not response.strip() or len(response) > limit:
                st.error("Enter a clarification of 1–3000 characters, or type skip to decline.")
            elif os.getenv("GOOGLE_API_KEY"):
                reply = response.strip()
                answer = "I prefer not to provide additional information." if reply.casefold() == "skip" else reply
                conversation.history.append(ChatMessage("user", reply))
                conversation.queue("resume", answer)
                st.rerun()
    else:
        st.caption("Select New dream in the sidebar to begin another exploration.")


def journal_view(journals, profile):
    st.write("Entries are stored locally in SQLite. Journal access for an investigation requires your permission.")
    with st.form(f"add_journal-{profile}", clear_on_submit=True):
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
            with st.expander(redact_text(f'{row["entry_date"]} · {row["text"]}')[:80]):
                st.text(redact_text(row["text"]))
                st.caption(redact_text(row["mood"]))
                if st.button("Delete entry", key=f'delete-{row["id"]}'):
                    journals.delete(profile, row["id"])
                    st.rerun()


def developer_view(conversation):
    st.caption("Actual runtime events may include personal text. Nothing is exported automatically.")
    for message in conversation.history:
        if isinstance(message, ChatMessage) and message.kind == "error":
            st.error(redact_text(message.text))
    snapshot = conversation.snapshot()
    if not snapshot or not snapshot.values:
        st.info("Execution details will be available after an investigation starts.")
        return
    state = DreamState.model_validate(snapshot.values)
    if state.user_id != conversation.profile or state.session_id != conversation.thread_id:
        st.error("The saved checkpoint does not belong to this conversation.")
        return
    session = conversation.session
    st.write("Thread", conversation.thread_id)
    st.caption(f"Gemini attempts: {state.model_calls} · successful tools: {state.tool_successes}/{state.tool_calls} "
               f"· execution: {state.elapsed_seconds:.1f}s")
    checkpoints = list(session.graph.get_state_history(session.config(conversation.thread_id)))
    st.json({"checkpoint": snapshot.config["configurable"], "pending_nodes": list(snapshot.next),
             "checkpoint_count": len(checkpoints)})
    with st.expander("Inspect saved state changes"):
        saved = st.selectbox("Saved checkpoint", [s for s in checkpoints if s.values.get("dream_text")],
                             format_func=lambda s: s.config["configurable"]["checkpoint_id"])
        if saved:
            st.text(f"Next nodes at this checkpoint: {', '.join(saved.next) or 'None'}")
            st.json(redact(DreamState.model_validate(saved.values).model_dump(mode="json", exclude={"messages", "agent_trace"})))
    st.code(session.graph.get_graph().draw_mermaid(), language="mermaid")
    with st.expander("Actual retrieved passages"):
        for source in state.retrieved_sources:
            st.text(redact_text(f"{source.chunk_id} · {source.category} · cosine distance {source.distance:.3f}"))
            st.text(redact_text(source.text))
            st.caption(redact_text(f"{source.title} — {source.author}"))
    for event in state.agent_trace:
        label = " · ".join(str(event[key]) for key in ("agent", "event", "class", "kind") if event.get(key))
        with st.expander(redact_text(label)):
            st.json(redact(event))
    with st.expander("Pydantic state (messages shown separately above)"):
        st.json(redact(state.model_dump(mode="json", exclude={"messages", "agent_trace"})))


def main():
    st.set_page_config(page_title="DreamScape AI", page_icon="🌙", layout="wide")
    st.title("DreamScape AI")
    st.caption("Three collaborating agents · local research retrieval · cautious personal reflection")
    st.info("Dream interpretations are exploratory. They cannot establish a diagnosis, predict events, or determine a universal symbol meaning.")
    settings = Settings.from_env()
    conversation = st.session_state.get("conversation")
    busy = conversation is not None and conversation.phase == Phase.ANALYZING
    profile = st.sidebar.text_input("Local journal profile", "student-local", max_chars=60, disabled=busy)
    st.sidebar.caption("Profiles organize local journals without authentication. Use on your own trusted computer.")
    st.sidebar.write("Model", redact_text(settings.model))
    if conversation is None or (not busy and conversation.profile != profile):
        conversation = st.session_state.conversation = Conversation(profile)
    if st.sidebar.button("New dream", disabled=busy):
        st.session_state.conversation = Conversation(conversation.profile)
        st.session_state.workspace = "Conversation"
    section = st.sidebar.radio("Workspace", ["Conversation", "Journals", "Developer logs"], key="workspace", disabled=busy)
    conversation = st.session_state.conversation
    if busy or section == "Conversation":
        conversation_view(conversation, settings)
    elif section == "Journals":
        journal_view(Journals(settings.data_dir / "journals.sqlite3"), conversation.profile)
    else:
        developer_view(conversation)


if __name__ == "__main__":
    main()
