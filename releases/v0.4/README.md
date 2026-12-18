# Grove v0.4 — compact CPU experiments

**No general response accuracy is established.** This is a source-tree release, not a hosted binary release. Scores include failures. Select Lite INT8 for the faster of the two Lite formats; use Standard if optimizing the neural score on the synthetic diagnostic alone. v0.3 Lite still beats both on familiar paraphrases.

## Evaluation protocol

`benchmark1000.jsonl` is a frozen, programmatically generated diagnostic with 1,000 unique prompts. No case-insensitive exact prompt matches the compact v0.4 train or validation set. This is **not** a blind test of the assistant. The developer saw the cases while implementing handlers, and many rows differ only in values, board names or subjects. Reference questions may share answers with training data. The geography table is available to the assistant. Do not extrapolate to real users. The 104 paraphrases are familiar-topic questions from v0.3; the older lab contains eight prompts.

|Neural model|Correct /1000|Paraphrases /104|Lab /8|Bytes|
|---|---:|---:|---:|---:|
|Nano|2|1|0|67,788|
|Distilled Nano|1|0|0|67,788|
|Micro|55|51|0|177,860|
|Lite|73|76|0|721,588|
|Lite Q4|72|72|0|520,128|
|Standard|88|70|0|3,406,436|
|Plus|18|35|0|5,117,476|

v0.3 Lite scored 57/1000 and 84/104, Standard 45/1000 and 80/104. The v0.4 Nano distillation run used the v0.4 Micro teacher with mix 0.3, temperature 2; it **did not improve** the selected metrics. The new 4,773,760 parameter Plus ran just three epochs. Unequal training schedules prevent attributing results to size alone. All weights are experimental.

**Full Lite assistant:** 855 exact matches (150 geography, 80 instruction, 100 math, 75 logic, 100 passage, 100 electronics, 100 programming, 100 Pi commands, 50 memory). The other 100 troubleshooting replies contained reference keywords in suggestions and are NOT counted correct. All 45 generated fallback responses missed. The assistant got 98/104 and 3/8 on the older suites. The assistant never reads the fixture to answer a request. Each test uses its own session, supplied history only, and no personal document index.

`score04.py` reports both exact and normalized scores. Normalization accepts some equivalent units, accents, punctuation and short prefixes, preserving case in code and exact text operations. Empty replies, omitted units and troubleshooting keyword overlaps are separate outcomes, not successes. This is not a semantic judge; it cannot reliably identify hallucinations or partial correctness. Each `*-neural.jsonl` or `*-assistant.jsonl` line is `[response, route, grade, elapsed_ms]` aligned with the 1,000 fixture rows. `scores.json` records all 17 model evaluations, case counts, worker RSS and timings. All runs use greedy decoding up to 64 new tokens and strict context windows.

## Performance

`profile.json` reports process high-water memory, startup and 20 warm requests per setting after four warmups. Native 64-bit Linux x86-64, not ARM. One-thread medians: Lite 2.63 ms, Q4 5.99 ms, Standard 11.53 ms. Variable output lengths; not a throughput guarantee. Q4 saves ~28% on disk but was slower and did not consistently reduce process memory. No physical Pi thermal, power or latency data available. The OpenMP threshold exceeds individual projections in these releases, so thread-count differences may just be noise.

## Reproduction

Run in a clean checkout with v0.1–v0.3 models available, updated `grove` compiled and the optional PyTorch training environment active. `train04.sh` writes only to a new work directory. `package04.py` uses exclusive creation: use a separate working copy without existing v0.4 archives to repackage. Reports go under `releases/v0.4`.

```sh
python bench1000.py
sh train04.sh /tmp/train04
python package04.py /tmp/train04
GROVE_ROLLING=0 OMP_NUM_THREADS=1 python score04.py
python pi_profile.py --threads 1 2 > releases/v0.4/profile.json
```

The compact curriculum has 3,201 train and 187 validation records. Seed 42, 96 byte merges, 8% dropout, batch 32, cosine decay. Training history and SHA-256 file digests are in `manifest.json`. The reference torch version was 2.6.0. `GROVEC04` stores each 32 projection coefficients as 16 bytes and one float scale, with float embeddings and direct packed decoding. Only the new native runtime reads this format. `convert.py --int4` requires a chat model with width divisible by 32.

## External check

After freezing the handlers, we ran the first 1,000 test questions from [GSM8K](https://github.com/openai/grade-school-math) in source order. **0/1000 for Lite and 0/1000 for its assistant**. The strict metric compares the entire stripped response to the final numeric target after removing commas from the reference. It does not award credit for an explanation containing the right number. No example solutions or reference answers are passed to the model. Long questions may exceed Lite's context. This is an out-of-template word-problem check, not a measure of everyday conversation or standard chain-of-thought GSM8K evaluation. `external.json` records the source SHA-256 and zero-based correct indices. Reproduce with `OMP_NUM_THREADS=1 GROVE_ROLLING=0 python external04.py /path/to/grade_school_math/data/test.jsonl`.
