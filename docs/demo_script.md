# Four-minute live demonstration

Use the **actual app and real Gemini calls**, never test doubles or fabricated screenshots. Prepare the index and fictional journals beforehand, verify free quota, and run the explicit live smoke tests. The video is not supplied by this implementation. Because model routing is not deterministic, rehearse and select real examples that actually trigger each route; do not promise that every model run will take a chosen route.

| Time | Live action and proof |
|---|---|
| 0:00–0:20 | Enter “I arrived late for an examination and could not find the room” in Conversation. Answer about dream emotions, then enter “I have an exam next week and have been studying” as waking context. Enter `skip` for mood, acknowledge the data notice and select Start investigation. |
| 0:20–1:05 | While running, show stage updates and agent events. In Developer logs, identify three role names, SystemMessage and HumanMessage, Gemini AIMessage tool request, matching ToolMessage call ID, and following AIMessage using results. |
| 1:05–1:35 | Open actual retrieved passages and source metadata. Show Chroma vector count/dimensions from the actual indexing output. Open the Investigator and Researcher Pydantic state updates. |
| 1:35–2:05 | Show validated Evaluation, justified criterion values, deterministic scores, route and cautious personalized explanation. State that scores are project heuristics, not probabilities. |
| 2:05–2:55 | Open a genuinely paused sparse-context conversation. Show ASK_USER in Developer logs and Agent 1's question in Conversation. Send a reply through the same chat input. Verify the thread ID and updated findings in Developer logs. |
| 2:55–3:35 | Show a genuine RESEARCH_AGAIN run: specific evaluator feedback, subsequent researcher input, retrieved evidence and before/after hypothesis changes. Show reevaluation and FINISH. |
| 3:35–4:00 | Show measured tests and limitations. Mention MemorySaver process lifetime, optional SQLite journals, Gemini free-tier key, local embeddings, no diagnoses/predictions and account-specific quota. |

For a research-revision example, provide a dream about an examination and an ambiguous personal association, or ask to explore a historical hypothesis: the evaluator should challenge unsupported certainty if the researcher produces it. Do not inject an intentionally false hypothesis into normal application state just to create a video. If a live run does not produce a revision, collect another real run or report the missing evidence honestly. Offline tests prove graph branch mechanics separately but do not meet the live demonstration requirement.

Gemini can take longer than four minutes across multiple runs. Prepare **genuine existing investigations** in separate local browser sessions and show their saved checkpoints during the recording, while resuming at least one live. Do not describe edited or prerecorded output as a current model response. Do not expose your API key or private journals.
