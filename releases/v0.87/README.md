# Ordinary chat accuracy, v85–87

Try **Who wrote Pride and Prejudice?**, **What is the chemical symbol for gold?**, **How many feet are in a mile?**, **What is 15 percent of 200?** or **Define gravity**. No model download or slash commands. Measurements use the existing Pint engine. These lookups operate after earlier handlers, saved corrections, documents and packs. Generic noun definitions apply only in Local tools mode. No neural weights were changed. The new route addresses missing data and dispatch, not unconstrained generation, multi-hop reasoning or novel paraphrases.

## Evaluation

Each call uses Assistant.ask with a fresh session, Local tools and no separately installed knowledge packs or user corpus. Baseline disables the new final lookup; previous answers here were mostly the generic guide. Old commands such as `/convert` already worked. The zero baselines apply only to the specified templates and samples, not to all of Grove.

- **v85**: Bowserinator/Periodic-Table-JSON elements 1–118, two prompts per element. Atomic number (first numeric field) 0→118; case-sensitive symbol token 0→118. 100 fixed-seed percentage questions (integer results, base a multiple of 100), 0→100. Goodbooks first 300 distinct English-language original titles with a known year in each cohort, exact normalized first-author match: 0→123 before 1900, 0→6 since. **Goodbooks became reference data in v86**, so these author questions are not valid tests of v86 or later. See [data credits](../v0.85/README.md).
- **v86**: [new catalog](../v0.86/README.md). On benoitvallon/100-best-books (all records, including ambiguous titles, prompt “Who wrote TITLE?”), original 0, v85 32, v86 59. Among 67 single attributions, eight did not exactly match. On itmmckernan/triviaJSON literature questions starting with “Who wrote ”, no edits or options, 0→0→3 of 17. Catalog coverage does not solve indirect clues. Same normalized scoring, no adjustments for alternate spellings, missing answers counted wrong. External question sources may describe the same books as the catalogs by design.
- **v87**: [v26 external numeric cases and exclusions](../v0.26/README.md), rephrased as “What is X UNIT in UNIT?” rather than `/convert`. v86 0→481/487 via ordinary chat, 0.1% relative or 1e-9 absolute tolerance on first numeric field. All six source disagreements retained. Reused cases; measures reachability, not a new conversion algorithm. Unrelated inputs like “how many dogs are in a park” are not conversions.

## Reproduce from repository root

Only data files are downloaded; no external repo scripts. Use an empty temporary folder, with normal runtime dependencies and Pint 0.25.2. All inputs are checked against SHA-256. Optional data rebuild requires the additional packages described under v85.

```sh
d=$(mktemp -d)
get() { curl -fsSL -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/$1/contents/$2?ref=$3" -o "$d/$4"; }
get zygmuntz/goodbooks-10k books.csv 6dd165b555a7b47b2dd36743a425776e641ff50c books85
get Bowserinator/Periodic-Table-JSON PeriodicTableJSON.json a4859536499c2cb7ddf2666d8273e4ec98084d0a elements85
get benoitvallon/100-best-books books.json 5e716ee7ef003309cb68a317487ded6faaa421c6 best86
get itmmckernan/triviaJSON literature.json 28bfd2da6d11a51ae805cb06c6d373cfa369cf31 trivia86
export OPENBLAS_NUM_THREADS=1
python compare85.py "$d"
python compare86.py "$d"
python compare87.py "$d/units.tgz"
patch -s -o "$d/base87.py" assistant.py < releases/v0.87/assistant.patch
sed "s|  assistant.py|  $d/base87.py|" releases/v0.87/frozen.sha256 | sha256sum -c -
for v in 85 86; do
  patch -s -o "$d/assistant.py" "$d/base87.py" < releases/v0.$v/assistant.patch
  sed "s@  assistant.py@  $d/assistant.py@" releases/v0.$v/frozen.sha256 | sha256sum -c -
done
# Optional: rebuild bundled tables
get nltk/nltk_data packages/corpora/wordnet.zip 96f9b3252457a2b97e52aec64c3dfceeb5c312d5 wn85.zip
get mledoze/countries countries.json 6c664e0cd98199a5b5073f3349a3e44bf5279fac countries.json
get datasets/population data/population.csv e4add90c036201a59e6d31b684386e43568c6600 population.csv
get ropensci/gutenbergr data/gutenberg_metadata.rda 82746e4f90729b17a9732a4cefc3a1c53d0af025 gutenberg_metadata.rda
python build85.py "$d"
python build86.py "$d"
```
