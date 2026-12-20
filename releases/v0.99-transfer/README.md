# Semantic transfer fallback

Local tools → Default only, after existing routes and before Guide. Install the NQ training pack ([credits](../../packs/README.md)), [MiniLM](../v0.41/README.md), and build the [dense index](../v0.64/README.md). Generated 267 MiB index ignored, cached in RAM; no Pi performance claim. Requires matching installed pack digest. Remove models/nq64.npz to disable. No generator changes. `assistant.patch` restores prior dispatch in a disposable checkout.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python packs08.py --db preview-packs.db install nq
python dense64.py preview-packs.db
python fetch08.py /tmp/grove08 nqtrain nqdev
python evaluate_transfer100.py /tmp/grove08 preview-packs.db 0 300
python evaluate_transfer100.py /tmp/grove08 preview-packs.db 2200 500
python evaluate_transfer100.py /tmp/grove08 preview-packs.db 2700 500
```

Uses existing [v65 selector](../v0.65/README.md) on up to 16 nearest nonidentical examples from 40 dense neighbors, no lexical hit prerequisite. Logit ≥0, not a probability. Displays the related question: transfer may be wrong, outdated or answer a different relation. No independent source verification. Pilot initially used ≥2 (zero transfers), chose zero from pilot sweep (29 exact of 35). Reproduction with current settings uses zero; threshold counters include both.

Paired fresh Assistant sessions, NQ pack only, local atlas enabled, compare fallback off/on with first-line train06 normalized exact match against any accepted answer. Not set completeness. compare_lora99.sample shuffles deduplicated NQ dev with seed 1999, removes normalized training duplicates before slicing. Near duplicates remain by design. Previously used development corpus, not blind. First 500: 0 → 63 exact, 72 transfers. Next 500 unchanged settings: 0 → 33, 40 transfers. Combined 96/112 among transferred answers and 96/1000 overall. Earlier responses with citations on the same line can fail strict exact scoring; zero baseline does not mean no prior useful responses. No comparison with generated answers. Lowering to -1 would give 169/230 on these slices (diagnostic only).
