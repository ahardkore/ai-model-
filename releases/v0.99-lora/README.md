# Qwen3 short answers and related examples

Select Qwen3 0.6B Q4 and Reference QA. Install the nq pack for example retrieval; prose uses the v0.99-foundation reference setup. Defaults unchanged. Examples are analogies, not verification.

Google Natural Questions (Kwiatkowski et al.), NQ-Open (Lee et al.), CC BY-SA 3.0, see packs/README.md. Adapter trained on first-answer pairs using Qwen3-0.6B (Apache 2.0); experimental derivative shared under CC BY-SA 3.0. With the v0.99-runtime BF16 snapshot at /tmp/bf99 and Q4 installed:

```
export OPENBLAS_NUM_THREADS=1
python fetch08.py /tmp/grove08 nqtrain nqdev
python cache_lora99.py /tmp/grove08 /tmp/cache99.npz 384
python train_lora99.py /tmp/cache99.npz /tmp/adapter99.gguf
python compare_lora99.py /tmp/grove08 /tmp/adapter99.gguf 0 120
python transfer_lora99.py /tmp/grove08 /tmp/adapter99.gguf 120 80
python calibrate_related99.py /tmp/grove08 200 400
python validate_lora99.py /tmp/grove08 600 100
python validate_lora99.py /tmp/grove08 700 100
```

Rank 8 final MLP down projection, 320 fit/64 selection. Exact 3→4/120 but answer containment 9→8; with examples 21/80 both. Not loaded in chat. Reused shuffled dev, normalized training matches removed, not blind. Fresh sessions excluding source notes: 0→41/200 exact. Direct example retrieval beat hybrid 27→25 on last 100. No evidence generation beats retrieval.

Chat scores predate qualifier matching and 800-character prose. For historical evaluation apply context99.patch and reference_lora99.patch with patch -p0 in a disposable copy; validation.patch also restores the first run before direct comparison. assistant.patch and numpy.patch restore pre-experiment files separately. New behavior checked on lead vs son role questions, not yet rescored in aggregate.
