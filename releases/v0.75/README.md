# Cross-encoded source pairs (not deployed)

`OPENBLAS_NUM_THREADS=1 python compare75.py /tmp/hot74` with [v74 model](../v0.74/README.md) and [v50 HotpotQA sample](../v0.50/README.md) (Yang et al., CC BY-SA 4.0). Cross-encode individual passages and pairs involving at least one of two leading anchors. Compare unordered exact supporting pairs 64→71/100; 97 gold pairs were in the candidate set. Not answer accuracy.
