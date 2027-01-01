# Future options

Candidate integrations and ideas that have been evaluated and
deliberately parked. Each entry records why it is parked and what
would make it worth revisiting, so the evaluation does not have to
be repeated from scratch.

## openset-llm (evaluated 2027-01-01, against Grove 1.8.2)

[opensetlabs/openset-llm](https://github.com/opensetlabs/openset-llm)
is a patch set on PrismML's llama.cpp fork with custom AVX-512/AVX2
kernels for PrismML's ternary Bonsai 2 models, speculative decoding
with the model's own multi-token-prediction head, fused attention,
multi-request batching (`--multi`) and prefix-resume for agent
loops. It serves an OpenAI-compatible API (`/v1`) with no
authentication. MIT licensed; version 0.3.8 at evaluation time.
Vendor benchmarks (8 vCPU / 8 GB, CPU only): 27B at 17-20 tok/s
with 83.1% coding pass@1, 9B at 41-44 tok/s in 2.5 GB; methodology
and reproduction scripts are published in its `bench/` directory.

### Why it is parked

- **No fast path on Grove's hardware.** The speed comes from
  x86-64 AVX-512 VNNI+VBMI kernels (AVX2 gets a slower 256-bit
  path). ARM64 is documented as an untested fallback using the
  fork's stock kernel, and Apple Silicon is unsupported by its
  installer. Grove's fleet is ARM64 (Pi 5) and ARM32 (Zero W), so
  the advantage does not transfer.
- **Model lock-in.** Only PrismML's Bonsai ternary weights run
  through its fast kernels (pinned fork). It would not speed up
  existing `.grove`, GGUF or Ollama models; it is a new model
  family, not a faster engine for current ones.
- **No server authentication.** Its docs say to keep it on
  `127.0.0.1` unless something in front adds auth, which fights
  Grove's token-based cluster enrolment if it were used as a LAN
  worker.
- **Young project.** Pre-1.0, single-vendor models, benchmarks
  self-reported (though reproducibly documented).

### Zero-code trial (x86-64 machines only)

Grove's LAMQ adapter (`lamq88.py`) is already a generic
OpenAI-compatible client: default endpoint `127.0.0.1:8080`, and
it sends an `Authorization` header only when
`GROVE_LAMQ_API_KEY`/`LAMQ_API_KEY` is set, which openset-llm does
not need. On an x86-64 Linux host (or Docker, or Windows via
WSL2), run openset-llm and point a Grove model at it, e.g.
`lamq:http://<host>:8080/openset-llm`. This pairing is untested;
a short smoke test would confirm it.

Windows/WSL2 notes from its install docs: raise WSL2 memory in
`%USERPROFILE%\.wslconfig` (`memory=10GB` on a 16 GB PC, then
`wsl --shutdown`); install into the Linux home directory, not
`/mnt/c`; most Intel 12th-gen-and-newer CPUs lack AVX-512 and get
the AVX2 kernels (~0.7x of the AVX-512 path), while AMD Zen 4/5
gets the full fast path. `./install.sh --check` reports which
path a CPU gets.

### Revisit when

- An ARM64 fast kernel path lands with published measurements, or
- an x86-64 machine joins the fleet as coordinator or worker, or
- the server gains authentication, and/or the project reaches 1.0
  with independent benchmark confirmation.

### If adopted later

Add a first-class `openset:` backend mirroring `lamq88.py`
(explicit owner opt-in, same size caps and streaming handling),
dashboard model entries, and a `cluster_setup.py` worker backend
option. Ideas worth borrowing independently of openset-llm
itself: prefix-resume for long agent loops (their traces re-read
~19k instead of ~96k prompt tokens) and multi-request batching
for a coordinator serving dashboard and workers concurrently.
