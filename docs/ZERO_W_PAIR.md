# Two Raspberry Pi Zero W boards with Grove: feasibility

Status: implemented. Option B below is now the native cluster worker (`docs/CLUSTER.md`, "Raspberry Pi Zero W workers"). Option C is still not recommended.

## What the hardware allows

- Each Zero W has its own 512 MB of RAM (shared with the GPU), one ARMv6 core at 1 GHz, and WiFi only.
- RAM cannot be pooled. A process on one board cannot address the other board's memory, so there is no single 1 GB machine.
- Grove's Zero W profile (`docs/PI_ZERO_W.md`) runs `.grove` models up to 1 MiB. That ceiling is a decode-speed limit on ARMv6, not a RAM limit. Each board already runs these models locally with 2–4 MB per decoder process.

## Option analysis

### A. Two independent Grove nodes (no new code)

Install `install-zero-w.sh` on each board and point clients at whichever one is free. This already works.

- Benefit: two chat endpoints, and a failed board does not take the other down.
- Limit: no shared state or split work. Each board answers alone.

### B. Second board as a cluster worker (moderate work)

`docs/CLUSTER.md` describes registered worker agents. The coordinator sends `inference` jobs to a worker that advertises a model tag. `cluster_worker.py` already accepts an injectable `inference` callable (`self.inference`). By default it calls `ollama88.complete`.

- Blocker 1: Ollama has no ARMv6 build (per `docs/PI_ZERO_W.md`). The default inference path cannot run on a Zero W.
- Fix needed: supply a native `inference` callable that wraps the existing `worker.py` native decoder. The worker's model list would be limited to `.grove` tags that pass `pi_zero.model_allowed`.
- Blocker 2: tests use Docker. Docker does not target ARMv6, so the worker must be run with `tests` disabled.
- Benefit: the coordinator can spread concurrent chat requests across boards. Each worker runs one job at a time, so two boards give roughly two parallel requests.
- Limit: no larger model fits. Each request still runs on one board.
- Risks: TLS handshakes and the HTTP stack on a 512 MB ARMv6 board are untested. The worker reports its own memory and CPU, and those figures are not independently verified.

### C. Split one model across both boards (not recommended)

`docs/CLUSTER.md` lists multi-Pi model sharding as a known unsupported limit. Splitting a `.grove` decoder across two boards would need an activation transfer over WiFi for each generated token. That network round trip would likely dominate on a 1 GHz single core. Pooled RAM does not help here, because the models are already small and the constraint is decode speed.

## Recommendation

1. Start with **A** for the actual hardware: install the Zero W edition on both boards.
2. If the goal is more request throughput, build **B**. Scope it to a native inference callable, tests disabled, and a model allowlist, then measure on the real boards.
3. Do not pursue **C** unless a much faster decoder exists for ARMv6.

## Open questions for the owner

- Is the goal throughput (many requests), availability (failover), or a model larger than 1 MiB?
- Which `.grove` model should each board serve?
- Are the boards on a trusted LAN? (`--lan` has no password, and worker TLS needs a certificate.)
