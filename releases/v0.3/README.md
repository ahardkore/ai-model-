# Grove v0.3 · experimental native models

Use **Lite** for the best overall result on the new paraphrases, not Standard. The four native files live under `models/`; the manifest records their SHA-256 digests. This is a local experimental release, not a general conversational model. Try a new session with `In brief, describe a resistor.`

## Model-only exact matches

|Preset|Bytes|Parameters|Best epoch|Selection /142|Original /32|v0.2 selection /111|New paraphrases /104|Lab /8|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|Nano|67,769|30,912|16|0|2|2|4|0|
|Micro|177,841|106,880|16|36|2|39|69|0|
|Lite|721,569|582,400|13|106|7|52|84|0|
|Standard|3,406,417|3,130,880|6|90|4|41|80|0|

All evaluated with native greedy decoding, max 64 tokens, one OpenMP thread on x86-64 Linux. The 32/111 sets were used to select older releases, not to fit v0.3. On the same 32, Lite moved from 6 to 7; on the 111 it fell from 55 to 52. Micro moved from 2 to 2 and 29 to 39, respectively. The 142 examples were used to select v0.3 by lowest mean validation response-token loss, so don't treat them as independent tests. Native exact-match scoring uses the final reply only. Loss across releases is not comparable because the tokenizer and validation text changed.

The new probes use unseen wording but mostly familiar subjects and answers. Lite scored 50/50 on definitions, 14/14 on Linux commands, 19/20 on geography, **1/10 on Pi troubleshooting and 0/10 on reading**. Older Lite versions scored 1/104 and 50/104 overall. No model solved any of the eight broader lab questions. The separately scored assistant answered 2/8 using the calculator, not the trained weights. See `hybrid.json` and the per-size JSON reports for all answers, failures, latency and RSS. Shorter or broken responses can take less time; these are not fixed-length throughput benchmarks.

## Training and provenance

`curriculum_v3.py` generated the compact set: 2,496 training and 142 validation dialogues. Its optional full set has 24,439 training rows, predominantly arithmetic, **not used** for these weights. No imported teacher data, distillation or pretrained weights were used. Each model used seed 42, batch 32, length bucketing, 96 requested byte merges, 8% dropout, AdamW, cosine decay and patience 4. Nano through Lite used 16 epochs at initial rate 0.002. Standard used only six epochs at 0.0008 and is not a controlled comparison of model size. PyTorch 2.6 CPU, one thread. Run `./reproduce_v03.sh /tmp/experiment` with the trainer environment active and the updated native executable compiled. Keep prior releases in `models/` for comparisons. This regenerates weights and evaluation reports; timestamps, memory and numerical results can vary. The separate `rolling.json` is a runtime microbenchmark, not part of model selection.
