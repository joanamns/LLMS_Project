# Evaluation results and verification limits

Development host: Windows, Python 3.12.14. Evaluation date: November 19, 2026.

## Core verification

The final full run completed with **42 passed, 2 skipped** in **49.05 seconds**. Only the two opt-in real Gemini tests were skipped. The run enabled the actual local model/RAG test and included all three Streamlit tests. Machine-readable results are in `test-results.xml`.

Command: `RUN_RAG_TESTS=1 HF_HUB_OFFLINE=1 python -m pytest -q --junitxml=docs/test-results.xml` (environment variables were set using PowerShell on Windows). The pinned model weights had already been downloaded, so this run proved local embeddings/retrieval without network embedding calls. `pip check` reported **No broken requirements found**. Direct dependencies and a complete installed-environment lock are included.

Core tests execute the actual LangGraph/Pydantic/MemorySaver/tool runtime using a clearly labeled **fake provider**. This tests graph mechanics, not real Gemini behavior or scientific interpretation quality. They cover normal execution, context propagation, all three routes, checkpoint resume, journal isolation/consent, seven tool schemas, actual LangChain message classes and paired ToolMessages, citation/passage gates, schema failures, unchanged-revision rejection, and bounded errors/retries. The installed real Gemini adapter also constructs and binds all toolsets/native Pydantic schemas without a network call.

## Measured fixture metrics

See `offline_metrics.json` and reproduce with `python scripts/offline_metrics.py`. Its fixture branch accuracy is **3/3 initial routes**; the normal, clarification and research-revision fixtures require **5, 11 and 9 fake-provider attempts**, respectively. These three successful fixtures execute **10/10 requested tools successfully**, and their final citation IDs are valid within their synthetic retrieved sources. Their timings are recorded in JSON and are not Gemini latency measurements. These numbers do not include intentional failure fixtures in the wider suite.

## Real local RAG and interface

The real RAG integration test generated **384-dimensional nonzero MiniLM vectors**, stored them in persistent Chroma, retrieved the continuity/content-analysis note for a query about everyday experiences and emotions, preserved metadata, and reopened the collection successfully. It also tested missing/empty input and a strict-distance query returning no sources. This used actual downloaded weights and real Chroma, not a fake embedder. The RAG test took **40.158 seconds**, including cold model/library loading on this machine.

The standalone indexing command also completed successfully: **4 chunks, 384 dimensions**, collection `dreamscape_e56b8296b9f7`. The local working copy has a prepared index and the explicit fictional `synthetic-demo` journal profile. Generated databases/model cache are excluded from the source ZIP; recreate them with the documented commands.

All three Streamlit tests passed: startup/missing-key/consent validation; adding and viewing a fictional journal entry; and UI submission, interruption, real typed reply handling and resumption with the same thread/checkpointer. The last UI test deliberately injects a labeled fake provider inside the test harness; it verifies UI wiring, not real Gemini output. The normal application has no mock mode.

Separately, the actual Streamlit server started on loopback and `/_stcore/health` returned **HTTP 200, `ok`**. That temporary verification server was stopped afterward.

## Unverified and unmeasured

- No `GOOGLE_API_KEY` was available. Both real API tests remain unrun; no live-tested Gemini model identifier or live three-agent run is claimed.
- The configured model `gemini-3.5-flash-lite` was checked against official capability/pricing documentation. That does not verify this account's access, free quota or runtime compatibility.
- Dream-feature precision/recall/F1, real-LLM routing accuracy, semantic citation entailment accuracy and unsupported-claim rate have not been measured. They require real outputs and a manually labeled review set; fake outputs are not a substitute.
- No final live screen recording was produced. The demo script provides a plan for collecting genuine evidence; routes chosen by a model can vary.
- Team names/contributions, a final report PDF and public GitHub publication remain the team's responsibility. The delivered outline and template do not establish completion of those assignment items.

The project includes genuine provider invocation code and explicit live tests, but should not be described as fully live-verified or submission-complete until the outstanding evidence has been collected.
