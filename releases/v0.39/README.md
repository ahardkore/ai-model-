# Learned operation-sequence retrieval

Use `/word39` with the v0.11 coder. `OPENBLAS_NUM_THREADS=1 python train39.py` fits a sparse linear classifier using SciPy and NumPy, 12 epochs, seed 39. Uses the v0.38 GSM8K-derived bank (OpenAI, MIT, see ../v0.38/LICENSE). Retains sequences seen at least eight times: 4,901 examples, 158 labels. Features include normalized quantity positions, word pairs and question endings. Inference needs NumPy only for the selector; choose one example per top predicted sequence by content-word Jaccard overlap. Neither topic nor operator order guarantees matching operands or dependencies.

`python compare39.py /tmp/grade.jsonl` compares three retrieved examples against v0.38 on the same 1,290 questions with annotated operators. Exact operator character sequence in any example, not an answer score. 29 excluded. No Qwen inference in that diagnostic.

`OPENBLAS_NUM_THREADS=1 python answers39.py /tmp/grade.jsonl .cache/math39` runs both prompts on the seed-1212 64-question sample including abstentions as misses. Same interpreter, optional local model and token budget. A separate resumable checkpoint, not included in `/mathstatus`. Do not launch duplicate writers. Reused development evidence only.
