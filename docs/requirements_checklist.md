# Requirements traceability

The four-page instructor PDF is the primary assignment reference. The pasted request adds exactly three Gemini agents, Streamlit, seven tools, two feedback loops, local SQLite and local MiniLM + Chroma. The PDF permits other providers and does not require Streamlit; the user's stricter choices govern this implementation.

This mapping was prepared before implementation; entries below now point to the delivered package components. Actual results and verification limits are recorded in `evaluation_results.md`.

| Requirement | Implementation component | Observable verification |
|---|---|---|
| Three meaningful LLM agents | agents.py distinct prompts and structured schemas | injected model contract tests; opt-in live smoke |
| Shared Pydantic state, partial updates | state.py, workflow.py | graph snapshots and tests |
| Conditional routing | evaluator -> clarification/researcher/finish | all three paths tested |
| MemorySaver continuity | workflow.py compiled graph retained in Streamlit session | interrupt/resume same thread test |
| Conversational interface | `app.py` and `dreamscape/conversation.py` | deterministic intake, explicit consent, real graph progress, same-chat clarification, structured interpretation, reviewed links and rerun tests |
| Separate consent, journal choices and profiles | browser-local conversation state plus SQLite profile scoping | default-off permissions, save-once, journal deletion and profile-switch tests |
| Embedding vectors + vector DB | rag.py MiniLM and persistent Chroma | real vector dimensions and semantic retrieval integration test |
| At least three tools, custom tool, different sets | tools.py seven tools; custom entry-frequency analyzer | deterministic fixtures and tool schemas |
| Structured output | Gemini with_structured_output(Evaluation) | Pydantic validation + opt-in provider smoke |
| Actual message inspection | runtime.py | actual class names, call IDs, ToolMessage correlation |
| Prompts and history | prompts.py; state and bounded per-agent context | feedback observed by receiving model tests |
| Error handling and responsible AI | budgets, safe errors, evidence gate, prompts | quota, malformed output, unknown citation, limits tests |
| Reproducibility | requirements, README, corpus and indexing CLI | clean environment install and pytest |
| Six-page report, four-minute video | report_outline.md, demo_script.md | outline and timed script; student recording still needed |
| Three to four students, meaningful code contributions | team_contributions.md | factual placeholders; user supplies actual names/contributions |
| Public GitHub + repository ZIP | source deliverable + ZIP | archive manifest; publication requires user action |

Verification labels: offline tests do not demonstrate real Gemini execution. No credentials detected; live tests must remain explicitly unverified until enabled with a key. Do not use mocked application mode for the final video.

## User-requested acceptance tests

| Requested test | Delivered test / observable result |
|---|---|
| 1. Straightforward examination dream | `test_straightforward_three_agents` checks three roles, five fixture attempts and final output |
| 2. Personal context sensitivity | `test_personal_context_sensitivity` checks propagation of two different contexts; this is not a model-quality benchmark |
| 3. Clarification route | `test_clarification_interrupt_checkpoint_resume` and Streamlit pause/resume test |
| 4. Research revision | `test_research_feedback_changes_hypothesis`, invalid-citation revision and unchanged-revision rejection |
| 5. Genuine RAG | `test_real_minilm_chroma_vectors_semantic_retrieval` uses actual model weights and persisted vectors |
| 6. Custom pattern tool | `test_pattern_counts_once_per_entry_and_word_boundaries` checks duplicates, zero denominator and boundaries |
| 7. Pydantic structured output | offline schema validation + actual adapter binding; real provider parsing remains opt-in in `test_live.py` |
| 8. Checkpoint continuity | same-thread interrupt/resume, explicit serializer allowlist, checkpoint history assertions |
| 9. Message inspection | actual LangChain classes and matching call IDs in offline fixtures; genuine Gemini production code and opt-in live smoke |
| 10. Quota/API failure | injected 429, authentication and timeout tests; no uncontrolled retries |
| 11. No relevant source | empty retrieval fixture and real Chroma strict-distance empty retrieval |
| 12. Retry limit | repeated ASK_USER/RESEARCH_AGAIN and request/iteration/tool budget tests |

## Work the team must supply

Account-specific live Gemini verification and genuine live demonstration evidence; three or four student names and factual coding contributions; a final maximum-six-page PDF assembled from the outline; a maximum-four-minute real screen recording; and public GitHub publication/submission. These are not marked complete by source-code delivery or fake-provider tests.
