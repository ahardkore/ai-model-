# Grove v0.1 · experimental dialogue models

These are small training and deployment test artifacts, **not general-purpose assistants**. All weights started randomly. No pretrained model, downloaded text corpus or external inference API was used. The optional training environment used Python 3.11, CPU PyTorch 2.6.0 (CUDA build, no GPU available), NumPy 1.x and one training thread on x86-64 Linux. Raspberry Pi runtime speed has not been measured. All three native archives live in `models/`; compile `grove` on the target device.

| Preset | Parameters | Archive bytes | Selected epoch | Response validation loss | Validation exact | Independent suite exact |
|---|---:|---:|---:|---:|---:|---:|
| Nano | 28,864 | 62,239 | 5 | 3.0425 | 1/32 | 0/8 |
| Micro | 102,784 | 167,191 | 2 | 2.8713 | 0/32 | 0/8 |
| Lite | 574,208 | 700,679 | 5 | 2.5965 | 3/32 | 0/8 |

`foundation.py` generates 373 original records (341 training, 32 validation). Seed 42, 20 epochs, 16 examples per batch, shuffled buffer 256, 64 requested byte merges, response-only next-token loss including end of turn, AdamW at 0.003, gradient norm clip 1. Validation loss is full-precision, token-weighted and includes all assistant turns. Validation was used to select exports, not as independent evidence of quality. Some templates and topics overlap across splits. Exact scores use the quantized C++ export, greedy completion up to 64 tokens, and compare stripped responses (last response only for multi-turn rows). The independent sample suite in `evaluation.jsonl` is small and uses strict matching. No assistant tools are involved. The lowest validation loss does not guarantee accuracy.

See `manifest.json` for SHA-256 hashes and the individual JSON reports for complete per-epoch loss and per-case answers. Latency and RSS are host-specific observations. The models often produce incorrect numbers, fragments or repeated text. Rebuild with `./reproduce.sh /tmp/grove-reproduction` after following the training setup in the repository README. Random seeds are fixed; numeric differences across platforms and libraries may change results.
