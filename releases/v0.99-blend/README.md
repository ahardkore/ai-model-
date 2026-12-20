# Rejected open-domain routing experiment

No production change. Reproduce in a disposable checkout only. Follow [NQ setup](../v0.99-lora/README.md) and install the foundation indexes plus the Evidence reader dependencies. The patch is stored in rollback direction:

```
patch -R -p0 < releases/v0.99-blend/assistant.patch
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 python validate_blend99.py /tmp/grove08 600 200
```

Same reused NQ-Open development slice as the two prior chat runs, not a blind test. Local tools tried direct transfer for matching qualifiers and high relatedness, otherwise used the top three reranked title + prose candidates or the normal assistant fallback. No generator. Direct retrieval alone: 44/200. Experimental chat: 39/200, five gains and ten losses. Only 5/86 proposed extracts exact; 24 guide fallbacks all incorrect. The 15/18 close analogies cover only 9% of questions. This does not establish reliability across open-domain questions. Retained for diagnosis only. No evaluation data redistributed.
