# Reference QA — experimental, not default

Install the [local Coder model](../v0.11/README.md) and the [reference index and
cross-encoder](../v0.98/README.md), including the optional neural ranking steps.
Use the Reference QA profile and Qwen2.5 Coder 1.5B · Q4. Other models only get
the profile's short-answer instruction. The profile is in settings.json; add its
entry if keeping an older local settings file. No change to model weights.

After ordinary handlers and explicit grounding, for English what/which/who/where/
when/how questions ending in ? up to 220 characters, search ten BM25 candidates,
rerank, then prepend one title and up to 360 characters if score ≥3 and within
context. This relevance score is not calibrated confidence. The prompt preserves
conversation history. The reply includes the consulted excerpt, which can be
irrelevant or contradicted by the model. Missing index, absent optional weights
or dependencies, weak retrieval or insufficient space leave the normal short
prompt intact. No external calls at inference.

## Paired comparison

Run with OPENBLAS_NUM_THREADS=1 and the [v89 trivia JSON](../v0.89/README.md).

```
python compare_context99.py /tmp/general89 400 100
python validate_context99.py /tmp/general89 500 100
python compare_support99.py /tmp/general89 600 100
```

Seed 89, fresh sessions, no answer choices, identical short-answer instruction.
Use train06 normalization on the complete generated answer excluding the displayed
reference. Contains is a separate metric. These slices were previously used for
v98 search evaluation. Not a blind benchmark. Some questions require missing choices.

* Pilot: 3→14 exact (11 fixed, 0 lost), 46 passages. Simulated augmentation after
  baseline chat; unchanged answers reused if not retrieving.
* Actual profiles: 9→9 (4 fixed, 4 lost) then 7→10 (6 fixed, 3 lost). Combined
  16→19/200; 76 questions retrieved context. Two separate generations even for
  no-hit cases, so not every difference can be attributed to retrieval.
* Third slice only: a post-hoc simulation reusing the baseline if the new answer
  was not a whole token sequence in the title or excerpt yielded 11 instead of 10,
  restoring 1 out of 8 reversions. Not deployed.

This is weak evidence of improvement and poor overall accuracy. Do not pool the
pilot with the profile validation. assistant.patch restores the prior assistant
for historical v0.99-open checksums.
