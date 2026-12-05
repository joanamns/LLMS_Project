# References, corpus provenance and reuse

The supplied four-page `Project Guidelines.pdf` and all Python scripts/notebook source cells in `COE549-main.zip` were inspected. The GitHub main repository was also accessible: https://github.com/samer-saabjr/COE549 . Course concepts were adapted; course files, keys, notebook outputs and the instructor PDF are not redistributed in this repository. Instructor requirements and user-added technical choices are distinguished in the requirements checklist.

## Included corpus

`data/research/corpus.json` contains **original short reading notes**, not full downloaded books, article text or licensed figures. Every entry has source_id, title, author, URL, category, section, license and text. The project-guidance entry is explicitly not an external scientific source; its UCSC URL is related background, not the publisher of our guidance.

| ID | Underlying source | Use and limitations |
|---|---|---|
| FOGLI2020 | Fogli, Aiello & Quercia (2020), *Our dreams, our selves: automatic analysis of dream reports*, Royal Society Open Science 7:192080, DOI 10.1098/rsos.192080; https://pmc.ncbi.nlm.nih.gov/articles/PMC7481704/ | Original brief summary of continuity/content-analysis observations; original article is CC BY 4.0, as stated on PMC. Group evidence cannot prove an individual's unique interpretation. |
| FREUD1913 | Freud, *The Interpretation of Dreams*, A. A. Brill English translation, 1913; https://www.gutenberg.org/ebooks/66048 | Original historical reading note. Gutenberg lists the edition public domain in the USA. Original works should only be imported/redistributed after checking local rights. No book text included. |
| JUNG1916 | Jung, *Psychology of the Unconscious*, Beatrice M. Hinkle translation; https://www.gutenberg.org/ebooks/65903 | Original historical reading note on directed vs fantasy thinking. Not a claim that this early text represents all later Jungian thought. Gutenberg lists the translation public domain in the USA. No book text included. |
| PROJECT-SAFETY | Original DreamScape project guidance; related background https://dreams.ucsc.edu/ | CC0 project text, not empirical evidence. Explicitly separated from scientific and historical categories. |

PMC, UCSC and Gutenberg catalog metadata were accessible through browsing; one Gutenberg fetch initially returned 503, with the catalog and alternative HTML reference subsequently accessible. The expanded corpus now contains seven scientific sources, two historical perspectives and one project-guidance note. These short notes provide a limited research foundation rather than an exhaustive literature review. Dreams and daily journals used in tests are fictional. `tests/fakes.py` uses an explicitly synthetic source on `example.invalid` and is never used in the application.

To extend: verify access/reuse conditions, create a short accurate source note or permitted excerpt, add complete metadata, label scientific vs historical vs guidance, run `python -m dreamscape.cli index --rebuild`, and run the real retrieval test. Do not classify local safeguards or historical books as scientific studies. To use full licensed originals, retain required attribution and license information, and implement a corresponding loader/preparation command first.

## Expanded research notes (checked December 5, 2026)

The December 5 technical update added the following original reading notes. The app includes paraphrased notes, not source articles or figures; original reuse conditions are linked from each paper. Scientific notes describe study-specific findings and limitations, never fixed symbol meanings or individual diagnoses.

| ID | Primary reference |
|---|---|
| WAMSLEY2010 | Wamsley, Tucker, Payne, Benavides & Stickgold. *Dreaming of a Learning Task is Associated with Enhanced Sleep-Dependent Memory Consolidation*. https://pmc.ncbi.nlm.nih.gov/articles/PMC2869395/ — DOI 10.1016/j.cub.2010.03.027 |
| SCARPELLI2019 | Scarpelli, Bartolacci, D'Atri, Gorgoni & De Gennaro. *The Functional Role of Dreaming in Emotional Processes*. https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2019.00459/full — DOI 10.3389/fpsyg.2019.00459 |
| EICHENLAUB2018 | Eichenlaub et al. *Incorporation of recent waking-life experiences in dreams correlates with frontal theta activity in REM sleep*. https://pmc.ncbi.nlm.nih.gov/articles/PMC6022568/ — DOI 10.1093/scan/nsy041 |
| VALLAT2017 | Vallat, Chatard, Blagrove & Ruby. *Characteristics of the memory sources of dreams*. https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0185262 |
| WEINSTEIN2018 | Weinstein, Campbell & Vansteenkiste. *Linking psychological need experiences to daily and recurring dreams*. https://pmc.ncbi.nlm.nih.gov/articles/PMC5775982/ — DOI 10.1007/s11031-017-9656-0 |
| SCHOCH2019 | Schoch, Cordi, Schredl & Rasch. *The effect of dream report collection and dream incorporation on memory consolidation during sleep*. https://pmc.ncbi.nlm.nih.gov/articles/PMC6378621/ — DOI 10.1111/jsr.12754 |

## Technical primary references (checked November 19, 2026)

- Gemini model capabilities: https://aistudio.google.com/docs/models/gemini-3.5-flash-lite
- Gemini Developer API pricing: https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite
- Gemini terms and data use: https://ai.google.dev/gemini-api/terms
- Official LangChain Google integration: https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai
- Native Pydantic output: https://reference.langchain.com/python/langchain-google-genai/chat_models/ChatGoogleGenerativeAI
- LangGraph interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts
- Model and its license: https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2 (Apache-2.0)
- Chroma: https://docs.trychroma.com/

Official docs indicate capability and pricing, not successful live execution with this user's credentials. Google account-specific free quota and access must be verified using the live tests. The program never enables billing or silently changes models.
