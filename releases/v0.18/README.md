# Compact joint span reader

Use `/extract passage | question` (unless Qwen2.5 Coder is selected) or `/extract18` explicitly. `/extract10` and `/extract09` retain prior readers. No changes to `/fact`, `/evidence`, or book search.

Run `OPENBLAS_NUM_THREADS=1 python train18.py /tmp/train-v1.1.json /tmp/dev-v1.1.json` with PyTorch and the v0.9/v0.10 weights. NumPy only for inference. Candidate generation retains up to 32 contiguous spans of at most 16 tokens from the v0.10 scores. A 64-unit hidden layer ranks complete spans using boundary scores, internal competing boundaries, lexical overlap, question type and punctuation.

Repeat the v0.10 shuffle and holdout, skipping its first 36,000 training rows. Use the next 24,000; retain only full lists containing the annotated character range. Corrections and replay refer to exact training offsets, not normalized answer text. Ten epochs, seed 18. No development labels used for fitting. The baseline in reading.json is the first-ranked candidate before reranking. Reused full SQuAD 1.1 development set, normalized exact match and mean token F1 against best references. Supplied contexts, not open-domain retrieval. Correct answers 4678 → 4871; 543 fixes, 350 losses. No blind or Raspberry Pi evaluation.

SQuAD 1.1 Rajpurkar et al. and Wikipedia contributors, https://rajpurkar.github.io/SQuAD-explorer/ ; derived weights and results CC BY-SA 4.0 as in v0.6.
