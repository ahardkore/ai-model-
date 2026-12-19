# Optional WebQuestions transfer

`/fact46` keeps movie/music lookups and compares up to ten related WebQuestions examples with the existing NQ lexical shortlist using rank13. Extra examples start with position feature 1/3. Returns the training question with the guess, not a verified fact. `/fact` unchanged.

`python web46.py` recreates the compressed bank of 1936 single-answer training questions (id, text, answer). Berant et al. 2013 WebQuestions via [brmson/dataset-factoid-webquestions, 2016-05-04 6688908](https://github.com/brmson/dataset-factoid-webquestions/tree/668890853388010fe6ae9a5eb035a7917b88933b), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Historical records may be incomplete or outdated.

With NQ pack and v0.14–15 indexes installed, run `OPENBLAS_NUM_THREADS=1 python compare46.py /tmp/src08/nqdev` and `OPENBLAS_NUM_THREADS=1 python validation46.py`. NQ uses v0.15 selection, excludes token-identical supplemental candidates and rescores only the 522 questions where supplemental candidates can affect ranking. 151→149 there, implying 615→613 overall against the stored v0.15 baseline. WebQuestions validation excludes 241 non-single/empty records and 3 token sequence overlaps with either index or earlier cases. 20→78/511, diagnostic only, not independent acceptance. Similar or near-duplicate questions can remain. No training or automatic routing changes.
