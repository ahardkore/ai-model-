# Grove v0.2 — experimental native dialogue models

Three CPU runs, initialized from scratch. The models are still too small and narrowly trained for general chat. Try Lite on a fresh session with “Explain a CPU.” or “What is RAM?”. The latter was seen during training.

|Preset|Archive bytes|Selected epoch|Selection loss|Selection exact /111|Original 32: v0.1 → v0.2|Model-only suite /8|
|---|---:|---:|---:|---:|---:|---:|
|Nano|62,187|18|1.585|3|1 → 0|0|
|Micro|167,139|15|0.759|29|0 → 2|0|
|Lite|700,627|16|0.536|55|3 → 6|0|

`curriculum.py` generates 1,356 training records and 111 separate selection examples, seeded with the original 341 training rows. It preserves the previous 32 validation prompts for comparison. The splits share templates and topics, so these are not tests of broad generalization. No exact evaluation prompts appear in training. The original 32 were used for selection in v0.1, not in v0.2. Losses are not comparable between releases because validation text and tokenization changed.

Training used PyTorch 2.6 on x86-64 CPU, one thread, seed 42, 18 epochs, batch 32, dropout 0.1, cosine decay from 0.002 to 0.0002, 64 requested byte merges and patience four. No run stopped early. Weight tying was not enabled. Selection uses full-precision mean response-token loss. Exact scores use greedy native INT8 decoding up to 64 generated tokens, last reply only. The eight-question suite is unchanged and all three models missed all eight. `hybrid.json` is a separate assistant check: the calculator answered two arithmetic requests; neither success came from neural inference. Routing was developed with the eight prompts visible. The results are diagnostic, not a blind benchmark.

The JSON files contain raw responses and training curves. `validation` refers to the original 32, `selection` to the new 111, `lab` to the eight questions. `manifest.json` includes hashes. No physical Pi performance results are claimed. Reproduce with `./reproduce_v02.sh /tmp/grove-v02` after the training setup in the root README. Output goes to the new work directory; the prior release is not overwritten.
