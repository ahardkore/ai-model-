# Context correction for the compact reader

`/extract passage | question` now uses v0.19 unless the optional Qwen2.5 backend is selected. `/extract19` forces compact inference; `/extract18` is unchanged. No change to book, evidence or factual routing.

Run `OPENBLAS_NUM_THREADS=1 python train19.py /tmp/train-v1.1.json /tmp/dev-v1.1.json` with PyTorch and v0.18 dependencies. The frozen v0.18 score receives a learned adjustment based on question-token alignment inside each span and separately within 3, 12 and 32 tokens on either side. Embeddings are existing static Potion vectors. Inference needs NumPy, not torch.

Repeat v0.18 shuffle and exclusions, using the remaining 22,960 training questions after row 60,000. Keep 18,043 full lists containing the annotated span. Reserve the first 2,000 eligible questions for checkpoint and threshold selection (not article-disjoint), fitting on 16,043. Over eight epochs maximize fixes minus 1.35 times losses on validation. Epoch five, minimum score advantage 0.5. The remaining development evaluation uses all 10,570 supplied passages/questions from the previously evaluated split, not a blind test. No development labels in training or threshold selection. See reading.json for paired results.

SQuAD 1.1 Rajpurkar et al. and Wikipedia contributors, https://rajpurkar.github.io/SQuAD-explorer/ ; derived weights and results CC BY-SA 4.0 as in v0.6.
