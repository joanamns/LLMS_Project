# Stage 5.5 manual verification

Launch from the extracted repository with `python -m streamlit run app.py`. Have a ready local research index and authorize any live Gemini run. Start a new dream for each case and keep journal access and saving off unless you intend to test those separately. Use **More → Developer logs** to compare `sparse_input`, `reflection_quality`, and the Gemini request sequence. The table below describes what to check. Live output can vary.

| Case | What to verify |
|---|---|
| Bridge and graduation | The displayed explanation uses the specific bridge event and makes the career link tentative. If a rewrite runs, inspect its anchor guidance and confirm there was one rewrite. If both drafts fail review, the fallback identifies a quality-check failure. |
| Drinking water | Skipping context brings up the existing clarification. A substantive reply can supply additional dream details and feelings for the same investigation. |
| Seeing a door | Skipping and then declining leaves the meaning open due to insufficient information. The sparse ending uses no reflection rewrite. |
| Flying and achievement | Flight, choice, and celebration may connect to agency or shared recognition. The reading should preserve positive feelings and avoid repeating the same achievement claim in every section. |
| Childhood home and relocation | Keep the warmth and hesitation in view. Smaller rooms may suggest a changed perception without implying a restrictive upbringing. A reviewed memory-related alternative may appear. |

## Exact intake text

### Bridge and graduation

- **Dream** — I dreamed that I was standing on a bridge above a dark river. I wanted to cross it, but the bridge became narrower with every step. My friends were waiting on the other side, yet I couldn't reach them. Eventually, I stopped and looked down at the water.
- **Emotions** — Fear, hesitation, frustration and loneliness.
- **Waking context** — I am approaching graduation and uncertain about my future career. Some of my friends have already received job offers, and I feel that I am falling behind.
- **Mood** — Anxious, uncertain and under pressure.

### Drinking water and seeing a door

For separate runs, use “I drank water.” and “I saw a door.” Type `skip` for emotions, waking context, and mood. When asked for clarification on the water dream, describe an actual additional detail or use this fictional example for testing: “In the dream I was in a desert and the water tasted like salt. I felt relieved and then panicked. I’ve been training for a marathon.” For the door dream, type `skip` in response to the clarification.

### Flying and achievement

- **Dream** — I dreamed that I was flying above a beautiful city at sunrise. I felt completely free and could control where I was going. When I landed, my family and friends were waiting for me and celebrating.
- **Emotions** — Joy, freedom, confidence, excitement and pride.
- **Waking context** — I recently completed a difficult university project after working on it for several months. I feel proud of my progress and excited about my future.
- **Mood** — Optimistic, motivated and satisfied.

### Childhood home and relocation

- **Dream** — I dreamed that I returned to my childhood home. Everything looked familiar, but the rooms were much smaller than I remembered. I found an old photograph of my family. I felt happy looking at it, but when I tried to leave the house, I realized I didn't want to go.
- **Emotions** — Nostalgia, happiness, sadness and hesitation.
- **Waking context** — I am considering moving abroad for work. I am excited about the opportunity, but I am also worried about leaving my family and familiar surroundings.
- **Mood** — Hopeful but emotionally conflicted.

For a completed case, download **Keep this reflection** and compare the substance and source links with the displayed result. If a malformed character recurs, compare the original structured response in Developer logs with the displayed text and the UTF-8 Markdown file. A character present in the structured result has a different origin from a character that changes only during rendering.
