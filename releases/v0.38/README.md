# Retrieved demonstrations

`/word38` with v0.11 coder: stemmed FTS5 top 40, then stable sort by distance in explicit quantity counts. Exclude matching word sequences. Supply up to three examples, trimming to fit context. Evaluate via v0.37. No weight changes. Not in the ongoing v0.35 comparison.

`python build38.py /tmp/grade-train.jsonl` extracts 6,984 question/program pairs from [OpenAI GSM8K training data](https://github.com/openai/grade-school-math), MIT, see LICENSE. Substitutes earlier step names by numeric equality; equal numbers may refer to different quantities. Arithmetic checked at each annotation and final program, not semantic correctness.

`python compare38.py /tmp/grade.jsonl` measures whether any of three examples has the same sequence of arithmetic operator characters as test annotations; ignores operands, dependencies and parentheses. 29 questions with no extracted operators omitted. Seed 38 random baseline. operators.json uses original top 12 without count sorting, quantity.json uses current selection after inspecting first aggregate. Reused diagnostic, not a blind test or final answer accuracy.
