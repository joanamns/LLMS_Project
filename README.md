# HELMAK

**COE548 Final Project**

HELMAK is a Streamlit application for exploring possible connections between a dream and the dreamer's waking life. Three Gemini agents share structured findings in a LangGraph workflow. They extract personal context, retrieve relevant research, and check possible interpretations against the details the user supplied. The result is a tentative reflection with reviewed sources and a statement of uncertainty. HELMAK is intended for personal reflection and offers no clinical diagnosis or prediction.

## Setup

Use Python 3.12 and run these commands from the directory containing `app.py`. On Windows, use a short checkout path such as `C:\Projects\HELMAK` so the nested MiniLM cache paths stay within system limits.

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
Copy-Item .env.example .env
```

**macOS and Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Set `GOOGLE_API_KEY` in your local `.env` using a Gemini Developer API key. `GEMINI_MODEL` defaults to `gemini-3.5-flash-lite`. Choose a model available to your Google project that supports function calling and structured output. Gemini is the only external API used by the investigation. Billing and quotas depend on the Google project. Never commit the `.env` file.

Build the research index once and launch the app. On Windows, run the commands with `.\.venv\Scripts\python.exe` in place of `python` if you have not activated the environment.

```bash
python -m dreamscape.cli index --rebuild
python -m streamlit run app.py
```

The first index build may download the pinned MiniLM model. Open the local URL printed by Streamlit, typically `http://127.0.0.1:8501`. After changing the research corpus, rebuild the index using the same command or **More → Research library → Prepare research library**.

## Explore a dream

1. Describe a dream in the conversation. Answer the prompts about emotions, waking-life context, and recent mood. Type `skip` for any optional detail you prefer to omit.
2. Review or edit the collected details. Journal search and saving are separate opt-in choices. Select **Start investigation** to begin.
3. Watch the agent activity. If HELMAK asks for clarification, answer in the same chat or type `skip`. A research revision runs within the investigation when the Evaluator requests one.
4. Read the reflection and its reviewed sources. Select **Keep this reflection** to download a Markdown copy. Use **New dream** to clear the active conversation.

**More → Developer logs** shows the actual agent messages, tool-call IDs and results, retrieved passages, structured state, routing decisions, saved checkpoints, and Gemini request metrics.

## Architecture

| Agent | Responsibility | Tools |
| --- | --- | --- |
| Personal Context Investigator | Extracts dream details, feelings, and waking-life context. Generates a clarification question when needed. | `search_dream_journal`, `search_daily_journal`, `analyze_recurring_patterns` |
| Dream Theory Researcher | Retrieves research and proposes hypotheses with evidence and limitations. | `retrieve_dream_research`, `get_source_details` |
| Critical Evaluator and Coordinator | Checks hypotheses and citations, then asks for clarification, requests a research revision, or completes the reflection. | `validate_citations`, `score_interpretations` |

```mermaid
flowchart TD
  Start([Start]) --> I[Investigator]
  I --> R[Researcher]
  R --> E[Evaluator]
  E -->|ASK_USER| Q[Investigator formulates a question]
  Q --> C[Clarification interrupt]
  C -->|Resume the same thread| I
  E -->|RESEARCH_AGAIN| R
  E -->|FINISH| F[Finish]
  I -.->|Error| F
  R -.->|Error| F
  E -.->|Error| F
  Q -.->|Error| F
  C -.->|Error| F
  F --> End([End])
```

The nodes return partial updates to a Pydantic `DreamState`. LangGraph merges messages and appends trace events, queries, and clarification answers using reducers. The Gemini adapter uses native structured output for the agent response schemas. Tool requests execute Python functions and return LangChain `ToolMessage` objects tied to the original call IDs. `MemorySaver` checkpoints the graph by thread ID so clarification resumes from the saved state.

## Research and local data

The RAG corpus contains ten short, attributed research and guidance notes in [`data/research/corpus.json`](data/research/corpus.json). The app embeds them locally with `all-MiniLM-L6-v2` and stores the 384-dimensional vectors in Chroma. Cosine search, category filters, and diversity ranking help the Researcher retrieve relevant passages. The Evaluator checks citations against retrieved passages and distinguishes empirical observations from historical perspectives and speculation. See [source attribution and course resources](SOURCES.md).

Selecting **Start investigation** sends the supplied dream and context to Gemini. Authorized journal excerpts may also be sent. Developer logs can contain personal text. Use fictional examples for demonstrations and refer to the [Gemini API terms](https://ai.google.dev/gemini-api/terms) before entering personal information.

`local_data/` holds the generated Chroma index, the MiniLM model cache, and the SQLite journal database. It is ignored by Git. Journal profiles organize entries on a trusted local machine and provide no user authentication. Chats and checkpoints are held in the active session. Saved journal entries persist across restarts, and a downloaded reflection can be kept separately.

## Verification

The final submission suite recorded **164 passed, 0 failed, and 2 skipped** on Windows with Python 3.12. The two skipped tests require explicit Gemini authorization. Deterministic provider fixtures cover all three routes, checkpoint resumption, tool-message pairing, citation checks, and controlled errors. Two integration tests use actual local MiniLM embeddings and Chroma.

```bash
python -m pytest -m "not rag and not live"
```

After caching MiniLM with the indexing command, set `RUN_RAG_TESTS=1` and `HF_HUB_OFFLINE=1`, leave `RUN_GEMINI_SMOKE` unset, and run `python -m pytest -q` to include the two local RAG tests. For an explicitly authorized API check, configure a valid key and set `RUN_GEMINI_SMOKE=1` before running `python -m pytest -m live -s`. Live tests send fictional inputs to Gemini and consume quota.

To try the conversation manually, describe arriving late for an exam and being unable to find a pen. Enter `Anxiety and embarrassment` as the reported emotions and skip the waking-life context and mood. If HELMAK asks a follow-up, reply `I have several exams next week`. Use Developer logs to check whether a clarification resumed the same thread. The automated fixtures provide reproducible coverage of the route regardless of the model's choice.

## Repository layout

| Path | Contents |
| --- | --- |
| `app.py`, `assets/` | Streamlit entry point and interface styling |
| `dreamscape/` | Workflow, agent runtime, state, retrieval, journal storage, and interface components |
| `data/research/` | Attributed research corpus used to build the index |
| `tests/`, `scripts/offline_metrics.py` | Tests and reproducible fixture measurements |
| `SOURCES.md` | Research provenance and external resource attribution |
