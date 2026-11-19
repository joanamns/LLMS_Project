# DreamScape AI

A local, personalized dream exploration application for the **COE548 final project**. Three distinct Gemini agents exchange typed findings, research, criticism, and clarification through LangGraph. Explanations are exploratory: no diagnoses, prophecy, universal symbol meanings, or claim to a uniquely correct interpretation.

**Verification status:** see [measured results](docs/evaluation_results.md). Offline fake-provider tests do not prove Gemini works. A Google API key was unavailable during development, so live model execution and a live three-agent demonstration remain unverified. The application has no mock mode or paid-provider fallback.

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

The included [corpus](data/research/corpus.json) contains short, original, attributed research reading notes and clearly separated project guidance. The scientific note describes an openly licensed study; the historical notes refer to Freud and Jung primary works. This small starter corpus is suitable for demonstrating retrieval mechanics, not a comprehensive scientific knowledge base. See [corpus preparation and licenses](docs/sources.md). To expand it, add legally reusable text with the same metadata schema, then rebuild. Do not redistribute private course materials or entire copyrighted papers.

## Run

```bash
streamlit run app.py
```

Open the local URL printed by Streamlit (normally `http://127.0.0.1:8501`). Enter a dream, optional daily context, mood, dream emotions, and acknowledge the Gemini data notice. Journal search and saving are separate opt-ins. An analysis does not save a journal unless requested. The Analysis tab shows findings, hypotheses, sources, final interpretation and any clarification. Replying resumes the **same thread** using `Command(resume=...)`.

The local journal profile is a convenient namespace, **not authentication**. Run only on a trusted local computer, not as a shared public server. The UI binds to loopback by default. The profile selected in the UI is injected into tools; models cannot choose a different user or bypass the consent flag. Journal deletion is scoped to the active profile.

Use **Developer logs** to inspect real message class names, contents, tool arguments/results, structured Pydantic objects, partial-update fields, routing decisions and checkpoint IDs. The console prints message inspection too. Logs may contain your dream and bounded journal excerpts; they are not automatically written to disk. No remote tracing is enabled by this project. If your environment enables external tracing, disable it before using personal text.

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

The offline suite injects a labeled fake provider to test graph execution and contracts without consuming quota. It verifies both feedback loops, checkpoint resume, message pairing, permissions, scores, citations, structured validation, personal-context propagation, budgets and controlled failures. It cannot establish LLM quality or real Gemini compatibility.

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
