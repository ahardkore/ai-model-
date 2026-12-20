# Isolated general model comparison

Not a registered backend. No weights bundled. `fetch_general99.py /tmp/general99.gguf`
uses the manifest from https://github.com/Arp1tMoga/LFM2.5-2.6B-GGUF/tree/27eee858e416a7dd2ab267486201dfe7cc53811f
and checks all parts and final SHA256. This checks content identity, not publisher
provenance. Use Python 3.11 with llama-cpp-python 0.3.16. The isolated runner skips
compilation of the unsupported Jinja generation tags and passes token IDs explicitly.
Reset recurrent state for each trial. See ../v0.99-parity for template differences.

`compare_general99.py /tmp/general89 /tmp/general99.gguf 700 100` compares Coder
and LFM direct, temperature zero and 32 tokens. Exact 10 vs 13, normalized phrase
11 vs 15. Not a native reasoning-mode comparison. The examples99 experiment was
interrupted; no results claimed.
