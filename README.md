# HELMAK

A local, personalized dream exploration application for the **COE548 final project**. Three distinct Gemini agents exchange typed findings, research, criticism, and clarification through LangGraph. Explanations are exploratory: no diagnoses, prophecy, universal symbol meanings, or claim to a uniquely correct interpretation. The website is named HELMAK; the existing Python package remains `dreamscape` for compatibility.

**Verification status:** see the [original measured results](docs/evaluation_results.md). Phase 1 adds offline conversation tests covering intake, progress, checkpoint resumption, citations and privacy. Live Gemini execution and the three-agent demonstration require separate verification with your account.

## Dream studio update

HELMAK uses a local moonlit theme with native Streamlit controls, a compact top bar and responsive layouts. Agent findings and recent feedback appear directly in the workspace. Journals open from the top bar; Research library, Developer logs and profile settings are under **More**.

The Evaluator receives the original reported feelings and mood explicitly. Its prompt asks for a fresh personal reflection of at most 80 words plus a public evidence connection of at most 35 words, grounded in the user's concrete dream and waking context, with research evidence kept in separate fields. This is an output instruction, not a guarantee of live model quality; live Gemini responses still need separate verification.

The reflection also contains a verbatim dream anchor, an optional verbatim personal-context anchor, and a short public explanation of why that detail fits the tentative reading. Deterministic checks detect invalid anchors, obvious input repetition and copied research passages. A flagged final draft can receive one wording rewrite by the same Evaluator, within the existing request limit. If it still fails or no request remains, HELMAK explicitly leaves the meaning open. These checks are heuristics: lexical novelty does not prove semantic insight, and an interpretation can remain unhelpful despite passing them. The developer trace records the checks, rewrite attempt and fallback outcome.

### Completed reflection

The central reading and explanation reuse the selected dream anchor's exact content words. The combined text needs at least two distinct matches, or all available words when there are fewer than two. This is a grounding check alongside the existing checks for novelty, repetition, and accurate quotes. If a correction is needed, the existing single rewrite receives the eligible words, required count, and specific issues. A reflection that fails these checks gets a quality-check message. Sparse input after a declined or unhelpful clarification keeps the separate insufficient-information message.

See [Stage 5.5 verification scenarios](docs/stage-5.5-verification.md) to repeat the five manual cases.

The reflection opens with a title and central reading. When supported, it then explains relationships between dream elements, how reported feelings play into those events, waking-life connections, and distinct assessed alternatives. Research observations come from existing reviewed citations. A tentative application and limitation can accompany an observation, and the original source link and its category remain visible. The reflection ends with its specific uncertainty and an optional question. Sparse dreams can result in shorter reflections or an explicit insufficient-support response.

**Keep this reflection** downloads the same substantive result and reviewed links as Markdown. The result and export use the same structured fields, including real journal frequency counts only when authorized and relevant. The expanded sections are optional and the existing concise opening limits still apply. There is no extra Gemini request for the layout or export.

- The agent workspace shows real node starts, tool activity, structured outputs and handoffs, including research revisions and clarification loops.
- Review and edit collected details, then select **Start investigation**. The Gemini acknowledgment gate has been removed; journal search and local saving remain optional, off by default. Starting sends the supplied dream and context to the configured Gemini API.
- Save a local Markdown reflection, or explicitly add context and re-explore. Re-exploration creates a new thread and retains real clarification answers; it is not an automatic retry.
- Browse source notes by category in **Research library** and select **Prepare research library** after updating the corpus. The app rejects stale indexes rather than quietly retrieving obsolete material.
- Journal summaries come from SQLite, and recurring-pattern counts shown in explanations come directly from Python calculations. Journal search remains scoped to the current local profile.
- Retrieval uses actual MiniLM vectors, category filtering and maximal marginal relevance for source diversity. Query embeddings are cached in memory; retrieval results still come from Chroma. Rebuilding removes obsolete passages and records a corpus fingerprint.
- The evaluator checks that citation evidence belongs to the assessed hypothesis, records changed/removed hypothesis IDs, and stops gracefully when the remaining request budget cannot support another round.

After updating code or the theme, stop the old Streamlit server and restart it. Rebuild the expanded index with `python -m dreamscape.cli index --rebuild`, or use the Research library button. Your existing journals are separate from the research index.

## Architecture

```mermaid
flowchart TD
  Start --> Investigator
  Investigator --> Researcher
  Researcher --> Evaluator
  Evaluator -->|FINISH| Finish
  Evaluator -->|RESEARCH_AGAIN + targeted feedback| Researcher
  Evaluator -->|ASK_USER + missing context| Question[Investigator formulates question]
  Question --> Pause[LangGraph interrupt]
  Pause -->|Command resume with real user answer| Investigator
  Finish --> End
```

| Agent | Responsibility | Toolset |
|---|---|---|
| Personal Context Investigator | Extract dream and waking facts, supported connections, journal patterns; act on clarification | `search_dream_journal`, `search_daily_journal`, `analyze_recurring_patterns` |
| Dream Theory Researcher | Generate targeted semantic query, develop competing hypotheses, revise criticized claims | `retrieve_dream_research`, `get_source_details` |
| Critical Evaluator and Coordinator | Assess consistency, source support, assumptions, decide route, write cautious explanation | `validate_citations`, `score_interpretations` |

These are three logical LLM agents with distinct prompts. Tool interaction and final schema generation can be separate calls inside one agent. Deterministic support nodes handle routing, interrupt and finish.

## Install (Python 3.12 recommended)

Open a terminal **in this repository directory**. Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt
Copy-Item .env.example .env
```

macOS/Linux:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

`requirements.txt` pins the tested direct dependencies. `requirements-lock.txt` records the complete Windows/Python 3.12 environment and is used in the Windows command above for the same-platform recreation. Other platforms may need platform-specific transitive wheels. The first install includes CPU-capable PyTorch and can require several hundred MB. Do not install into the system Python.

## Gemini setup and zero-cost operation

Create an API key in [Google AI Studio](https://aistudio.google.com/app/apikey). Use a project on the **Gemini Developer API free tier with billing disabled**. Edit your local `.env`:

```dotenv
GOOGLE_API_KEY=your_local_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Never commit `.env` or paste the key into the UI or logs. `ChatGoogleGenerativeAI` is explicitly configured with `vertexai=False`, zero automatic retries, a timeout and a bounded output. No cloud embeddings, web grounding, paid research API, or alternate provider is used. The application cannot determine or enforce your Google project's billing status; a key from a billed project can incur charges. The request budget limits calls, not dollars. Check your account configuration yourself.

**Model selection checked November 19, 2026:** Google lists `gemini-3.5-flash-lite` as stable, supporting text output, function calling and structured outputs, with free-tier input/output. See [model documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) and [pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite). Documentation verification is not an account-specific availability or runtime test. **Live-tested model identifier: none yet.** Run the opt-in tests below to establish it for your account. If access changes, explicitly select another documented free-tier model in `.env` and retest; there is no automatic model fallback.

## Prepare local research and journals

```bash
python -m dreamscape.cli index --rebuild
python -m dreamscape.cli seed
```

Indexing downloads the pinned `sentence-transformers/all-MiniLM-L6-v2` revision once and generates 384-dimensional normalized embeddings on CPU. Chroma stores actual vectors, chunk text, source IDs and metadata in `local_data/chroma`. Later retrieval works locally from the model cache. A missing index is a controlled error, not a keyword fallback. `seed` adds only fictional entries to the `synthetic-demo` profile; it does not affect another profile. SQLite initializes automatically.

The included [corpus](data/research/corpus.json) contains ten short, original, attributed reading notes: seven scientific sources, two historical perspectives and one project-guidance note. It covers waking-life continuity, learning, emotional salience, recurring themes, memory sources and recall limitations. It remains a curated collection rather than a comprehensive scientific knowledge base. See [corpus preparation and licenses](docs/sources.md). To expand it, add legally reusable text with the same metadata schema, then rebuild. Do not redistribute private course materials or entire copyrighted papers.

## Run

```bash
streamlit run app.py
```

Open the local URL printed by Streamlit (normally `http://127.0.0.1:8501`). Use **Conversation** to describe a dream, then answer one question at a time about dream emotions, waking-life context and recent mood. Type `skip`, `I don't remember`, `I'm not sure`, or `I'd rather not share` to leave an optional field blank. Intake is deterministic and the browser session retains your replies through reruns.

Select **Start investigation**. Searching existing journals and saving this exploration are separate opt-ins. The app constructs `DreamState` from the collected fields and starts one LangGraph thread. Agent cards update from actual task-start events; tools, outputs and handoffs come from the graph stream. A research revision runs automatically when the evaluator requests it.

If the evaluator asks for information, the Investigator's actual question appears in the chat. Reply through the same input or type `skip` to decline. The application resumes the **same thread** from its `MemorySaver` checkpoint via `InvestigationSession.resume` and `Command(resume=...)`. The final interpretation and reviewed research links appear in the conversation. If there is a reflection question, use it as a prompt for personal reflection.

Select **New dream** in the sidebar to clear the conversation and its in-memory investigation. **Journals** lets you add, find, view and delete entries in the current local profile. **Research library** exposes original references, notes, source categories and index preparation. An opted-in exploration saves its dream and any waking-life context locally when the investigation completes. Clarification responses and conversation history are kept in memory for the session.

The local journal profile is a namespace for a trusted local computer. The UI binds to loopback by default. Changing the profile clears the active conversation, journal choices, agent activity and checkpoint access. The profile and journal permission are injected into the tools. Journal deletion is scoped to the active profile.

Select **More → Developer logs** to inspect message classes and contents, tool call IDs and responses, retrieved passages, structured Pydantic state, routing feedback, the graph and saved checkpoints. The existing trace and console may contain your dream and bounded journal excerpts. If your environment enables external tracing, disable it before using personal text.

### Sparse dreams and the follow-up question

Gemini can choose to finish even when a dream report is too thin to interpret. A deterministic rule in the Evaluator node prevents that. If Gemini returns FINISH but the dream has fewer than `DREAMSCAPE_MIN_DREAM_WORDS` words (default 6), or the preferred hypothesis scores below `DREAMSCAPE_MIN_PERSONAL_CONSISTENCY` (default 0.6) for personal consistency, the route becomes ASK_USER while a clarification remains. The Investigator then asks one question in the chat. If the answer adds real material (dream details, feelings or waking events), the run finishes with a normal reading, which still goes through the usual reflection checks; dream details and feelings from the answer can be quoted like the original report. If the answer is a `skip`, a decline or a one-word reply and the report stays too thin, the reflection is marked insufficient support and leaves the meaning open; no rewrite request is spent on it. Developer logs record a `sparse_input` event, and the `route` event shows Gemini's choice and the effective one. Set either value to 0 in `.env` to disable that check.

### Gemini request diagnostics

After a run, a failure, or a clarification pause, open **More → Developer logs → Gemini request diagnostics**. The table shows each recorded logical Gemini request with its operation, duration and outcome. Expand a request for UTC timestamps, model, timeout, schema, any available HTTP status and token counts, validation outcome, and remaining budget. When the provider supplies no token usage, the record shows **Unavailable**. A local diagnostic explains a check that never invoked Gemini, such as a missing key or exhausted budget.

Provider success means the adapter returned. Structured parsing, Pydantic validation, and the existing evidence and reflection checks have separate outcomes. A result can return from Gemini and still be rejected by one of those checks. HTTP 429 without a structured quota-window identifier is reported as rate or quota exhaustion with an unknown window.

**Total Gemini invocation time** sums the timed adapter calls. The existing aggregate execution metric also includes local tool work and validation, so the two measures differ. A logical LangChain invocation is the unit used by the request budget. It is not an HTTP packet or dispatch count. The installed adapter was checked offline for one dispatch on simulated HTTP 503 and 504 responses in both call phases. SDK behavior can differ across versions.

The new records keep request metadata only. The older message trace remains available for debugging. To verify diagnostics offline, run `python -m pytest tests/test_diagnostics.py tests/test_adapter.py tests/test_ui.py`. To inspect a live run in the UI, use the manual conversation check below with an authorized key and open the request details after the run pauses or stops.

MemorySaver retains workflow continuity during the active process/browser session. Streamlit stores the compiled graph in `st.session_state`, so ordinary reruns retain checkpoints. A process restart or a new browser session loses those checkpoints. SQLite journals survive restarts. MemorySaver is not durable journal storage.

Console alternative:

```bash
python -m dreamscape.cli analyze
python -m dreamscape.cli graph
```

## Test

```bash
python -m pytest -m "not rag and not live"
```

The offline suite injects a fake provider in tests. It verifies conversational intake and explicit start, both feedback loops, same-thread resume, permissions, rerun deduplication, citations, developer inspection, budgets and controlled failures. It also checks that node starts precede provider calls and that the activity panel reflects actual outputs and routing. Real inference must be verified separately.

For the Stage 5 contracts and presentation, run `python -m pytest tests/test_stage5.py tests/test_ui.py`. The synthetic fixtures cover distinct dream scenarios, rejected evidence references, legacy and extended structured outputs, one bounded rewrite, and display/download agreement. These checks do not measure live model interpretation quality.

### Manual conversation check

With the local index built and an authorized Gemini key, say “I arrived late for an exam and couldn't find my pen.” Reply “Anxiety and embarrassment,” then `skip` for waking-life context and recent mood. Review the notice, leave both journal options unchecked and start the investigation. If the evaluator asks a clarification, answer “I have several exams next week” in the chat. Check that the same thread contains the question, reply and final interpretation. If the evaluator completes directly, use the separate automated clarification test for reproducible branch coverage. Verify the displayed links against Developer logs and select **New dream** to check that the conversation resets while journal entries remain.

Real embeddings + Chroma (downloads model if uncached):

```powershell
$env:RUN_RAG_TESTS="1"
python -m pytest -m rag -s
```

Explicit real Gemini smoke tests, with a key in `.env` and free-tier quota available:

```powershell
$env:RUN_GEMINI_SMOKE="1"
python -m pytest -m live -s
```

On macOS/Linux prefix the command with `RUN_RAG_TESTS=1` or `RUN_GEMINI_SMOKE=1`. The first live test checks function calling, a matching ToolMessage, a follow-up model call and native Pydantic parsing. The second builds real vectors and executes the three-agent graph. It may ask one clarification and consume up to the configured request budget. Do not run live tests casually as part of routine unit testing.

## Limits and error handling

The default path uses about five Gemini calls: Investigator schema; Researcher tool request + schema; Evaluator tool round + schema. Authorized journal tools add a call. A clarification question and revisions add calls. Every attempt is counted, including failed requests. Defaults are 16 requests, one automatic research revision, one clarification, 15 principal node executions and four tool calls per agent invocation. `.env.example` exposes these limits. Tool errors become real ToolMessages; malformed structured output and quota errors stop safely, without retry storms. No Python tool executes shell commands or external writes.

Citation validation only accepts IDs from actual retrieved passages. A second deterministic gate checks exact supporting excerpts and scientific source categories while the evaluator handles semantic support. It can request a targeted revision. Unsupported or unreviewable output at the limit is replaced with a qualified stop message. These checks reduce risk, but LLMs can still produce unsupported prose: manual review is necessary. Heuristic scores use 25/30/30/15 percent weights and are never probabilities. Source selection uses cosine distance with a configurable cutoff, which is an engineering threshold, not scientific confidence.

## Submission preparation

- [Requirement traceability](docs/requirements_checklist.md)
- [State, nodes and tool architecture](docs/architecture.md)
- [Measured tests and remaining verification](docs/evaluation_results.md)
- [Six-page report outline](docs/report_outline.md)
- [Four-minute live demo script](docs/demo_script.md)
- [Team contributions template](docs/team_contributions.md)
- [Course adaptation and source attribution](docs/sources.md)

The instructor requires three to four students, meaningful coding contributions from everyone, a public GitHub URL, repository ZIP, a maximum six-page PDF and a maximum four-minute screen recording. This delivery supplies source, ZIP and report/demo preparation. Team names, truthful contributions, account-specific live verification, the final PDF and the actual video must be completed by the team. Nothing has been published externally.

## Repository layout

```text
app.py                       Streamlit UI and session retention
dreamscape/
  conversation.py            deterministic intake and browser-local conversation state
  config.py                  environment and bounded settings
  schemas.py                 validated findings, hypotheses and evaluation
  state.py                   Pydantic shared state and reducers
  database.py                parameterized local SQLite journals
  rag.py                     chunking, local MiniLM, persistent Chroma
  tools.py                   seven tools and deterministic calculations
  prompts.py                 role-specific prompts and safeguards
  runtime.py                 real tool execution and message inspection
  agents.py                  three agents and evidence validation
  workflow.py                graph, MemorySaver, interrupt/resume
  cli.py                     indexing, fictional data, console execution
data/research/corpus.json     attributed starter corpus
tests/                       fake-provider, actual RAG, opt-in Gemini tests
docs/                        architecture, checklist, results and submission aids
```
