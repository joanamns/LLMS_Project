# Six-page report outline

Draft structure only. Replace placeholders with actual team names, screenshots, live evidence and contributions. Keep the final exported PDF at **six pages maximum**, including references if the instructor counts them. This outline covers all twelve topics in the instructor PDF; it is not a claim that the final report/video has been submitted.

## Page 1 — Overview and architecture

Application objective, limits of dream interpretation, motivation for distinct context/research/critique responsibilities. Include the actual LangGraph diagram from `python -m dreamscape.cli graph`. Describe the normal path and both feedback loops. Identify exactly three logical LLM agents and deterministic support nodes.

## Page 2 — State design, nodes and continuity

Summarize `DreamState` data types, optional models, counters, reducers and partial updates using the architecture table. Show one real before/after checkpoint from the application. Explain stable thread ID, MemorySaver, interrupt/Command resume and process-only durability; distinguish SQLite journals.

## Page 3 — Tools and RAG

List seven tools by assigned agent and identify the custom pattern-frequency algorithm. Describe cleaning, overlap, local MiniLM embeddings, dimensions, Chroma persistence, cosine retrieval, bounded chunks and metadata. Include a real query/result and evidence that vectors were stored. State the small original-note corpus's limitations and its attribution/licensing choices.

## Page 4 — Structured output, routing and messages

Show the Evaluation schema and one genuine validated instance. Explain `next_action`, targeted feedback, citation and exact-passage gates, heuristic scoring and bounded routing. Include a compact actual SystemMessage/HumanMessage/AI tool-request/ToolMessage/subsequent AIMessage log excerpt with matched IDs. Do not use fake-provider logs as live evidence.

## Page 5 — Prompting, development and results

Discuss distinct role prompts, minimization, untrusted-data boundaries, grounded uncertainty and prior-feedback inclusion. Explain original adaptations from course examples. Present measured automated results from `evaluation_results.md`, distinguish fake-provider and real-RAG tests, and insert live test evidence only once actually obtained. Quantitative items may include vector dimensions, measured routing fixture accuracy, tool execution success, call counts and execution time. State which quality metrics are unmeasured; never invent precision/F1 or unsupported-claim rates.

## Page 6 — Reproducibility, limitations, contributions and references

Summarize Python version, dependency lock, key/model configuration, index command, run/test commands and privacy/free-tier constraints. Identify live-tested model only if tested. Add real team coding contributions for three or four students (all must code), remaining limitations and concise references to the course, official docs and corpus sources. Include GitHub public URL **[TEAM TO ADD]** and demonstration link **[TEAM TO ADD]**.
