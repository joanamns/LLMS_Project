# Research and software attribution

HELMAK ships original reading notes in [the research corpus](data/research/corpus.json). Each entry records its source, category, section and reuse information. The scientific entries summarize study-level findings. The historical entries provide context for theoretical perspectives.

| Source ID | Reference | Category |
| --- | --- | --- |
| FOGLI2020 | [Our dreams, our selves: automatic analysis of dream reports](https://pmc.ncbi.nlm.nih.gov/articles/PMC7481704/) — Alessandro Fogli; Luca Maria Aiello; Daniele Quercia | Scientific |
| WAMSLEY2010 | [Dreaming of a Learning Task is Associated with Enhanced Sleep-Dependent Memory Consolidation](https://pmc.ncbi.nlm.nih.gov/articles/PMC2869395/) — Erin J. Wamsley; Matthew Tucker; Jessica D. Payne; Joseph Benavides; Robert Stickgold | Scientific |
| SCARPELLI2019 | [The Functional Role of Dreaming in Emotional Processes](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2019.00459/full) — Serena Scarpelli; Chiara Bartolacci; Aurora D'Atri; Maurizio Gorgoni; Luigi De Gennaro | Scientific |
| EICHENLAUB2018 | [Incorporation of recent waking-life experiences in dreams correlates with frontal theta activity in REM sleep](https://pmc.ncbi.nlm.nih.gov/articles/PMC6022568/) — Jean-Baptiste Eichenlaub et al. | Scientific |
| VALLAT2017 | [Characteristics of the memory sources of dreams: A new version of the content-matching paradigm to take mundane and remote memories into account](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0185262) — Raphael Vallat; Benoit Chatard; Mark Blagrove; Perrine Ruby | Scientific |
| WEINSTEIN2018 | [Linking psychological need experiences to daily and recurring dreams](https://pmc.ncbi.nlm.nih.gov/articles/PMC5775982/) — Netta Weinstein; Rachel Campbell; Maarten Vansteenkiste | Scientific |
| SCHOCH2019 | [The effect of dream report collection and dream incorporation on memory consolidation during sleep](https://pmc.ncbi.nlm.nih.gov/articles/PMC6378621/) — Sarah F. Schoch; Maren J. Cordi; Michael Schredl; Bjorn Rasch | Scientific |
| FREUD1913 | [The Interpretation of Dreams](https://www.gutenberg.org/ebooks/66048) — Sigmund Freud; translated by A. A. Brill | Historical |
| JUNG1916 | [Psychology of the Unconscious](https://www.gutenberg.org/ebooks/65903) — C. G. Jung; translated by Beatrice M. Hinkle | Historical |

The Freud and Jung entries refer to the Brill and Hinkle English translations, respectively. The `PROJECT-SAFETY` entry is original project guidance (CC0). Its [UCSC Dream Research link](https://dreams.ucsc.edu/) provides related background. The corpus contains no full articles, books or figures.

## Software and course resources

- The project adapted workflow and tool-calling concepts from the [COE549 course examples](https://github.com/samer-saabjr/COE549).
- The agent workflow uses [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) and the [LangChain Gemini integration](https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai).
- Local retrieval uses [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) (Apache-2.0) with [Chroma](https://docs.trychroma.com/).
- The user interface uses [Streamlit](https://docs.streamlit.io/).
