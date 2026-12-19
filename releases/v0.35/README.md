# Worked-example arithmetic experiment

Select the v0.11 Q4 coder and try `/word35 Three bags contain eight oranges each. Five are eaten. How many remain?`. Four authored demonstrations precede the question. The v0.12 interpreter checks the generated arithmetic, not the underlying reasoning. No new weights or change to `/word`.

Run `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -u compare35.py /tmp/grade.jsonl .cache/math35` using the GSM8K test file and optional model from v0.12. This can take hours on CPU. Resume with the same command and model; do not run two writers. One Boolean or null per method and question is checkpointed locally. Null counts as a miss. Compare exact numeric answers with v0.12 on identical questions. The first 64 repeat seed 1212. Remaining examples are shuffled with seed 35 and split into 192 and the remainder. Files paired-0.json, paired-64.json and paired-256.json are disjoint, not cumulative. All questions previously used for lightweight model evaluation. No independent acceptance claim.

`/mathstatus` or `python progress35.py` reads the pinned 1,319-question run at `.cache/math35` without loading weights. The checkpoint identifies dataset and solver source bytes, not model weights. Only questions with both entries contribute to scores; null is a completed abstention. The status describes saved work, not process liveness. Cache files are local and may disappear with the sandbox.

Scheduling: within each report split, evaluate at most eight questions per solver before switching. Each individual result is saved atomically. Resuming skips completed predictions including nulls. The v0.35 run switched from split-sized batches during its first candidate block.
