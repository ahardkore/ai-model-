# v89–91: real CPU inference and option-order sensitivity

Select Qwen2.5 Coder 1.5B · Q4 and ask `/stablechoice What is the capital of France? | Madrid | Berlin | Paris | Rome`. Unlike `/choose`, this sorts by text, scores the canonical order and its reversal, realigns by option and sums label logits. The result maps back to the original position. Deterministic ties use canonical order. Two evaluations per question. Order stability does not imply correctness. The default remains unchanged.

## Results

External [triviaJSON general](https://github.com/itmmckernan/triviaJSON/tree/28bfd2da6d11a51ae805cb06c6d373cfa369cf31), not redistributed. Retain WH questions ending in ?, ≤220 characters, with 1–5 normalized answer words. Deduplicate normalized prompts, seed 89 shuffle, 1,288 eligible. No training here; pretraining overlap unknown. This is trivia originally written for choices, sometimes explicitly requiring them. Not a general conversation or independent knowledge estimate.

- `results.json`: first 100 with choices withheld. Fresh Assistant.ask sessions, fixed short-answer profile, no knowledge packs. Local tools returned Guide throughout. Qwen3 0.6B 1 exact, Qwen2.5 Coder 1.5B 10 exact; 3 and 11 contained the normalized target respectively. Normalization strips articles and punctuation; aliases and extra explanations can miss. Elapsed times exclude model loading. Different model families and tuning, not a controlled parameter-count comparison.
- `options.json`: same questions with original alternatives shuffled (seed 90), evaluated via the same prediction functions as `/choose`, then reversed. Compact 27, Qwen3 37, Coder 45 correct in first order. 56 and 64 changed selections on reversal, with 27 and 41 correct reversed.
- `mirror.json`: next 100, Coder first order vs mirrored. 44→50, 17 fixed/11 lost. Small sample, insufficient evidence of a reliable population gain. Both choice scripts exclude duplicate options or absent keys; none excluded here. The format change is not a free-response gain.

## Reproduction

Use Python 3.11 and normal project dependencies. [Qwen3](../v0.9/README.md) and [Coder](../v0.11/README.md) are optional, checksum-verified GGUF downloads, not committed. No Ollama server required. From root:

```sh
CMAKE_BUILD_PARALLEL_LEVEL=2 CMAKE_ARGS='-DGGML_NATIVE=ON -DLLAMA_CURL=OFF' python -m pip install llama-cpp-python==0.3.16
python fetch09.py
python fetch11.py
d=$(mktemp -d)
curl -fsSL -H 'Accept: application/vnd.github.raw+json' 'https://api.github.com/repos/itmmckernan/triviaJSON/contents/general.json?ref=28bfd2da6d11a51ae805cb06c6d373cfa369cf31' -o "$d/general"
patch -s -o "$d/original.py" assistant.py < releases/v0.89/assistant.patch
sed "s|  assistant.py|  $d/original.py|" releases/v0.89/frozen.sha256 | sha256sum -c -
sha256sum -c releases/v0.89/mirror.sha256
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
python compare89.py "$d/general" 0 100
python compare90.py "$d/general" 0 100
python compare91.py "$d/general" 100 100
```
