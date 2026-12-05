"""Run with: streamlit run app.py. Production mode always uses Gemini."""
import os
from urllib.parse import urlsplit

import streamlit as st

from dreamscape.agents import Agents
from dreamscape.config import Settings
from dreamscape.conversation import ChatMessage, Conversation, INPUT_SCHEMA, INTAKE, Phase, RunProgress, declined
from dreamscape.database import Journals
from dreamscape.rag import KnowledgeBase
from dreamscape.runtime import ExecutionError, redact, redact_text, safe_error
from dreamscape.state import DreamState
from dreamscape.workflow import InvestigationSession
from dreamscape.rag import read_corpus
from dreamscape import ui


def display_progress(progress):
    with st.chat_message("assistant", avatar=":material/nights_stay:"):
        status = st.status(progress.label, state=progress.status, expanded=False)
        for event in progress.events:
            status.write(event)
    return status


def display_message(message):
    with st.chat_message(message.role, avatar=":material/nights_stay:" if message.role == "assistant" else ":material/person:"):
        text = redact_text(message.text)
        if message.kind == "error":
            st.error(text)
        elif message.kind == "notice":
            st.info(text)
        elif message.kind == "result":
            # Put the answer first; keep the complete, downloadable reflection available.
            sections = {part.split("\n", 1)[0]: part.split("\n", 1)[1]
                        for part in text.split("### ")[1:] if "\n" in part}
            if "Best-supported interpretation" in sections:
                st.markdown("### Your reflection\n" + sections["Best-supported interpretation"])
                if "Uncertainty and limitations" in sections:
                    st.caption(sections["Uncertainty and limitations"])
                if "For your own reflection" in sections:
                    st.markdown(sections["For your own reflection"])
                with st.expander("Full reflection"):
                    st.markdown(text)
            else:
                st.markdown(text)
            if message.sources:
                with st.expander(f"Reviewed sources · {len(message.sources)}"):
                    for source in message.sources:
                        st.link_button(redact_text(f"{source.source_id} · {source.title} ({source.category})"),
                                       redact_text(source.url))
            st.download_button("Keep this reflection", text, file_name="helmak-reflection.md",
                               mime="text/markdown", key=f"reflection-{id(message)}")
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


def run_investigation(conversation, settings, board):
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
            conversation.activity.record(update)
            with board.container():
                ui.agent_board(conversation.activity, conversation.inputs)
            for event in progress.events[previous:]:
                status.write(event)

        pending, conversation.pending = conversation.pending, None
        try:
            run_settings = conversation.session.settings if conversation.session else settings
            journals = Journals(run_settings.data_dir / "journals.sqlite3")
            if pending:
                if not os.getenv("GOOGLE_API_KEY"):
                    raise ExecutionError("Configure GOOGLE_API_KEY before investigating.")
                action, answer = pending
                if action == "start":
                    state = DreamState(session_id=conversation.widget_id, user_id=conversation.profile,
                                       journal_access_allowed=conversation.journal_access_allowed,
                                       clarification_answers=conversation.retained_answers, **conversation.inputs)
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
            if conversation.activity.active:
                conversation.activity.statuses[conversation.activity.active] = "Stopped"
            conversation.activity.active = None
            conversation.activity.outcome = "Stopped"
            progress.label, progress.status = "Investigation stopped", "error"
    st.rerun()


def exploration_controls(conversation):
    with st.expander("Review or edit your details"):
        with st.form(f"review-{conversation.widget_id}"):
            labels = {"dream_text": "Your dream", "dream_emotions": "Dream emotions",
                      "daily_life_context": "Waking-life context", "reported_mood": "Recent mood"}
            revised = {name: st.text_area(label, conversation.inputs.get(name, ""),
                                          max_chars=INPUT_SCHEMA[name]["maxLength"],
                                          height=110 if name in {"dream_text", "daily_life_context"} else 75)
                       for name, label in labels.items()}
            if st.form_submit_button("Update details"):
                try:
                    conversation.update_details(revised)
                    st.success("Your details have been updated. Nothing has been sent yet.")
                except ValueError:
                    st.error("Keep a dream of at least five characters and stay within the field limits.")
    with st.container(key="explore-controls"):
        exploration_choices(conversation)


def exploration_choices(conversation):
    for field, label in (
        ("journal_access_allowed", "Allow journal search"),
        ("save_to_journal", "Save to my journals"),
    ):
        checked = st.checkbox(label, value=getattr(conversation, field), key=f"{field}-{conversation.widget_id}")
        setattr(conversation, field, checked)
    if st.button("Start investigation", type="primary", disabled=not os.getenv("GOOGLE_API_KEY"), width="stretch"):
        if os.getenv("GOOGLE_API_KEY"):
            conversation.queue("start")
            st.rerun()


def conversation_view(conversation, settings):
    if not os.getenv("GOOGLE_API_KEY"):
        st.warning("GOOGLE_API_KEY is missing. Configure your local .env before investigating. Journals remain available.")
    board = st.empty()
    with board.container():
        ui.agent_board(conversation.activity, conversation.inputs)
    content = st.empty()
    if conversation.phase == Phase.ANALYZING:
        # Explicitly clear the previous intake controls before the blocking graph run.
        # This also keeps the active agent board in view instead of stale chat bubbles.
        content.empty()
        run_investigation(conversation, settings, board)
        return
    with content.container():
        conversation_content(conversation, settings)


def conversation_content(conversation, settings):
    history = conversation.history[:-1] if conversation.phase == Phase.ANALYZING else conversation.history

    def transcript(messages):
        for message in messages:
            if isinstance(message, RunProgress):
                display_progress(message)
            else:
                display_message(message)

    if conversation.activity.outputs or conversation.activity.handoffs:
        transcript([m for m in history if isinstance(m, ChatMessage) and m.kind == "result"])
        if conversation.phase in {Phase.AWAITING_CLARIFICATION, Phase.ERROR}:
            last = next((m for m in reversed(history) if isinstance(m, ChatMessage)), None)
            if last:
                st.info(redact_text(last.text)) if last.kind != "error" else st.error(redact_text(last.text))
        with st.expander("Dream details & conversation"):
            transcript([m for m in history if not isinstance(m, ChatMessage) or
                        (m.kind != "result" and not (m.kind == "error" and conversation.phase == Phase.ERROR))])
        with st.expander("Detailed evidence & tool log"):
            ui.agent_details(conversation.activity)
    elif conversation.phase in {Phase.READY_TO_ANALYZE, Phase.ANALYZING}:
        with st.expander("Dream details & conversation"):
            transcript(history)
    else:
        transcript(history)

    phase = conversation.phase
    if phase == Phase.READY_TO_ANALYZE:
        exploration_controls(conversation)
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
                answer = "I prefer not to provide additional information." if declined(reply) else reply
                conversation.history.append(ChatMessage("user", reply))
                conversation.queue("resume", answer)
                st.rerun()
    else:
        if phase in {Phase.ERROR, Phase.FINISHED}:
            label = "Try this dream again" if phase == Phase.ERROR else "Add context and re-explore"
            st.caption("Starts a fresh run using your current details.")
            if st.button(label):
                conversation.prepare_reexploration()
                st.rerun()


def journal_view(journals, profile):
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
    counts = journals.counts(profile)
    for column, (label, key) in zip(st.columns(2), [("Dreams kept", "dream"), ("Waking-life entries", "daily")]):
        column.metric(label, counts[key])
    if not sum(counts.values()):
        st.info("No journal entries yet.")
    query = st.text_input("Find a journal entry", placeholder="A detail, feeling or theme…", max_chars=120).casefold().strip()
    for kind in ("dream", "daily"):
        st.subheader(kind.capitalize() + " journal")
        for row in journals.list(profile, kind):
            if query and query not in (row["text"] + " " + row["mood"] + " " + " ".join(row["tags"])).casefold():
                continue
            with st.expander(redact_text(f'{row["entry_date"]} · {row["text"]}')[:80]):
                st.text(redact_text(row["text"]))
                st.caption(redact_text(row["mood"]))
                if st.button("Delete entry", key=f'delete-{row["id"]}'):
                    journals.delete(profile, row["id"])
                    st.rerun()


def research_view(settings):
    ui.page_intro("Research library", "Sources", "")
    try:
        sources = read_corpus()
        kb = KnowledgeBase(settings)
        status = kb.status()
    except Exception as exc:
        st.error(safe_error(exc))
        return
    for column, (label, value) in zip(st.columns(3), [("Curated sources", len(sources)),
                                                    ("Scientific sources", status["scientific_sources"]),
                                                    ("Indexed passages", status["chunks"])]):
        column.metric(label, value)
    st.caption("Curated reading notes · scientific and historical perspectives labeled separately")
    if status["ready"]:
        st.success("Your local research index matches the current library.")
    else:
        st.warning("Prepare the updated research index before exploring a dream.")
    if st.button("Prepare research library", type="primary"):
        with st.spinner("Generating local embeddings and preparing the index…"):
            try:
                built = kb.build(rebuild=True)
                st.success(f'Prepared {built["chunks"]} passages with {built["dimensions"]}-dimensional local embeddings.')
                st.rerun()
            except Exception as exc:
                st.error(safe_error(exc))
    view = st.selectbox("Show sources", ["All perspectives", "Scientific research", "Historical perspectives", "Project guidance"])
    selected = {"Scientific research": "scientific", "Historical perspectives": "historical", "Project guidance": "project_guidance"}.get(view)
    for source in sources:
        if selected and source["category"] != selected:
            continue
        ui.source_card(source)
        with st.expander(f'Read note · {source["source_id"]}'):
            st.write(source["text"])
            st.caption(source["section"])
            st.caption(source["license"])
            st.link_button("Open original source", source["url"])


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


def select_workspace(section):
    st.session_state.workspace = section


def main():
    st.set_page_config(page_title="HELMAK", page_icon="🌙", layout="wide")
    ui.apply_theme()
    settings = Settings.from_env()
    conversation = st.session_state.get("conversation")
    busy = conversation is not None and conversation.phase == Phase.ANALYZING
    st.session_state.setdefault("workspace", "Conversation")
    with st.container(key="helmak-nav"):
        logo, new_dream, journal, more = st.columns([5, 1.5, 1.3, 1.1], vertical_alignment="center")
    with logo:
        ui.brand()
    if new_dream.button("New dream", key="new-dream", disabled=busy, width="stretch"):
        if conversation is None:
            conversation = Conversation("student-local")
        st.session_state.conversation = Conversation(conversation.profile)
        st.session_state.workspace = "Conversation"
    journal.button("Journals", disabled=busy, width="stretch", on_click=select_workspace, args=("Journals",))
    with more.popover("More", width="stretch"):
        st.button("Back to dream", disabled=busy, on_click=select_workspace, args=("Conversation",), width="stretch")
        st.button("Research library", disabled=busy, on_click=select_workspace, args=("Research library",), width="stretch")
        st.button("Developer logs", disabled=busy, on_click=select_workspace, args=("Developer logs",), width="stretch")
        profile = st.text_input("Local journal profile", "student-local", max_chars=60, disabled=busy)
        st.caption("Selected model: " + redact_text(settings.model))
    section = st.session_state.workspace
    if conversation is None or (not busy and conversation.profile != profile):
        conversation = st.session_state.conversation = Conversation(profile)
    conversation = st.session_state.conversation
    if busy or section == "Conversation":
        ui.studio_header(conversation)
        conversation_view(conversation, settings)
    elif section == "Journals":
        ui.page_intro("Local workspace", "Journals", "")
        journal_view(Journals(settings.data_dir / "journals.sqlite3"), conversation.profile)
    elif section == "Research library":
        research_view(settings)
    else:
        ui.page_intro("Developer logs", "Execution details", "")
        developer_view(conversation)
    ui.footer()


if __name__ == "__main__":
    main()
