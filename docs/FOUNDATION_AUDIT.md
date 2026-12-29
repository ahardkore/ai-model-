# Foundation audit: 200 foundational skills/tools vs Grove

Audited against the Grove codebase on `main` after PR #35 (REA CLI+MCP,
installer fence, quarantine downloads), plus Tranche 1 below. Statuses:

- **Present** — implemented and tested in Grove today.
- **Partial** — a bounded/subset version exists; the gap is noted.
- **Missing** — absent, but implementable within Grove's constraints.
- **Policy-gated** — deliberately not autonomous-capable: needs explicit
  owner permission per action (installs, credentials, host modification),
  or is refused by design. Grove-specific policy from the owner: downloads
  only into quarantine, never executed; nothing installs without explicit
  permission; REA only behind the stored legal acknowledgment.
- **Out of scope** — framed for hardware/cloud backends Grove (a local
  Pi-class appliance) does not have.

## Tranche 1 (this pass)

- **#87 OpenAPI consumption** — `openapi_tools.py`: bounded operation
  catalogs from OpenAPI 3.x JSON (YAML when PyYAML present); no network.
- **#101 PDF generation** — `pdfgen.py`: dependency-free multi-page text
  PDF writer with correct xref (wired into the dashboard as `pdfWrite`).
- **#131 Provenance** — `audit_trail.py`: hash-chained append-only JSONL;
  wired into the quarantine manifest (`prev`/`digest` per record).

## Tranche 2 (artifact generation)

- **#110 SVG charts** — `charts.py`: bar/line/scatter SVG from JSON specs,
  bounded (512 points), XML-escaped, deterministic, mode 0600.
- **#102 DOCX writing** — `docxgen.py`: minimal valid OOXML (3-part zip,
  fixed timestamps) with bold-title + line paragraphs. XLSX/PPTX/ODF
  generation remains future work.

## Tranche 3 (developer rigor)

- **#45 Lint gate** — `code_lint.py` (syntax errors, bare `except:`,
  undefined names via conservative scope analysis) wired into
  `autonomy_policy.safety`: newly-introduced errors send proposals to owner
  review; warnings ride along in `lint_findings`.
- **#44 Coverage** — `coverage_driver.py` runs the isolated unittest harness
  under stdlib `trace` inside the same container; `codeCoverage` action
  returns per-file executable/covered lines.
- **#28/#174 Fuzzing** — `fuzz_parsers.py` seeded mutational fuzzing with
  structural invariants per parser. First runs found real bugs, all fixed:
  invalid-XML characters in charts/DOCX, `TypeError` escapes in OpenAPI
  extraction, mixed-key/deep-nesting `TypeError`/`RecursionError` escapes
  in the audit trail, and strict-UTF8 crashes on corrupt manifest bytes.

## Tranche 4 (runtime conveniences)

- **#82 Push** — `push_events.py`: SSE listener on its own port (8081) so
  streams never squat bounded main-server slots; a watcher signatures the
  four job stores and publishes revision bumps; the dashboard's `pollJob`
  wakes on push with its timeouts as fallback. Same Host allowlist as the
  main server; payloads are revision counters only.
- **#89 Politeness** — `politeness.py` shared by `internet`, `web_access`,
  and `quarantine_download`: per-host pacing (0.25s default, env-tunable),
  Retry-After-aware bounded backoff for retryable statuses in web reads.
- **#98 Telemetry** — per-host fetch statistics recorded by all three
  fetchers, exposed as `fetch` in `/status`.

## Tranche 5 (learning experiments)

- **#166 Evolutionary search** — `evo_tuning.py` + `evoTune` action
  (local-only, like `systemTune`). Genome = the two existing tuning knobs;
  fitness = bootstrap stability of the median-of-R benchmark estimate
  minus sampling cost, probed from the deterministic suite on this host.
  Search is budget-capped (evaluations + wall clock), seeded, ledgered,
  and returns a proposal only. A sensitivity audit flags genes the
  fitness cannot observe (`ollama_context` under the deterministic suite)
  and resets them to base — drift is never presented as a finding.
  No numeric routing weights exist in Grove to search (tactics are a
  heuristic ladder), so the registry covers tuning knobs today.
- **#167 Bayesian optimization: deferred** — probe-based fitness is cheap,
  so BO adds modeling overhead without sample-efficiency benefit yet.

## Tranche 6 (artifacts, codec, mutation testing, profiling, lint warnings)

- **#102 XLSX writing** — `xlsxgen.py`: minimal deterministic SpreadsheetML
  (5-part archive, inline strings, fixed stamps); dashboard `xlsxWrite`.
- **#114 EPUB export** — `epubgen.py`: minimal EPUB3 with `# Heading`
  chapters; dashboard `epubWrite`.
- **#7 MessagePack** — `msgpack_codec.py`: bounded pure-Python codec for
  JSON-like values (strict decode: truncation/trailing bytes/extensions
  rejected); a library for future compact formats, not wired as a wire
  format anywhere.
- **#44 mutation testing** — `mutation_testing.py`: AST-derived mutants
  scored against a test suite that must pass unmutated first; CLI tooling.
- **#24 runner profiling** — `profile_driver.py` + `codeProfile` action
  (cProfile inside the same isolated snapshot as coverage/tests).
- **#45/#183 lint warnings** — `code_lint` now also reports unused imports
  and insecure call patterns as warnings (never gating by themselves).

## Tranche 7 (formats completed, property checking, plotting)

- **#102 PPTX + ODT** — `pptxgen.py` (PresentationML with master/layout/theme,
  title+bullet slides) and `odtgen.py` (ODF text, `#` headings), wired as
  `pptxWrite`/`odtWrite`. With DOCX/XLSX the office-format family is complete
  at the minimal-text level.
- **#28 property-based checking** — `proptest.py`: seeded strategies with
  greedy counterexample shrinking (ints, bools, texts, lists, sampled);
  exceptions fail the property. Library for test suites, like the fuzzer.
- **#109 notebook export** — `nbgen.py` deterministic nbformat-4 writer
  (`notebookWrite`); code cells carry no fabricated outputs.
- **#116 plotting** — histogram + box chart types in `charts.py`.

## Tranche 8 (docs, markup, media synthesis, fixes, semantic diff)

- **#37 doc generation** — `docgen.py` AST→Markdown API references (`docWrite`).
- **#103 Markdown→HTML** — `mdhtml.py` bounded, escape-first converter (`mdWrite`).
- **#106 PNG generation** — `pnggen.py` pattern specs → valid PNGs (`pngWrite`).
- **#107 WAV synthesis** — `wavgen.py` note sequences → 16-bit mono WAV (`wavWrite`).
- **#45 suggested lint fixes** — `code_lint.suggest_fixes` (candidate text for
  review; single-alias unused imports, bare `except:`; never auto-applied).
- **#48 semantic diffing** — `astdiff.py` qualified-name change summaries.
  Fuzzer now covers 18 targets.

## Tranche 9 (conversion, refactoring, pins, builds, charts, templates)

- **#119 conversion pipeline** — `format_convert.py` composes all artifact
  generators behind one target-format API (`convertWrite`).
- **#32 AST rename** — `refactor.py` conservative top-level rename with
  shadow refusals; draft output for review.
- **#30 dependency pins** — `depcheck.py` satisfied/missing/mismatch/
  unpinned/invalid reporting (no resolver by design).
- **#42 build generation** — `buildgen.py` pyproject.toml/Makefile from
  bounded specs (`buildWrite`).
- **#105 pie/donut charts** — wedge/donut rendering in `charts.py`.
- **#120 safe templates** — `templates.py` strict placeholder rendering
  (`templateWrite`).
- Fuzzer covers 23 targets.

## Tranche 10 (gated tier: verification probes & replication)

Owner-directed policy change: #175 and #191 move from the watchlist into
the REA gated tier — hosted (public) networks only, safety
acknowledgment required, installer confirmation for replication.

- **#175 Exploit generation → verification probes** — `exploit_poc.py`
  (`exploitPoc`): benign canary probes + mitigation reports; owner
  attestation and public-only target resolution enforced; artifacts are
  never executed by Grove.
- **#191 Self-replication → replica bundles** — `replication.py`
  (`replicaWrite`): deterministic hashed bundles for one allowlisted
  hosted target, audit-chained preparation record, `propagates: false`;
  transport/install stays with the owner's cluster/installer paths.
- Remaining watchlist (unchanged at Tranche 10): #56/#59/#62/#63, #73,
  #93/#100 — all moved to the gated tier in Tranche 11 by further owner
  direction (see below).

## Tranche 11 (gated tier completed: host mods, persistence, credentials, mail)

- **#56/#62/#63/#59 host/kernel/boot/VM artifacts** — `hostmods.py`
  (`hostModWrite`): sysctl drop-ins, systemd units, kernel-module
  skeletons (C/Makefile/DKMS), GRUB fragments, libvirt domains.
  Acknowledgment-gated; installer-class kinds need per-call installer
  confirmation; bundles carry manifests and rollback headers. Grove
  writes nothing to /etc, /boot, or a hypervisor itself.
- **#73 persistence creation** — `persistence.py` (`persistWrite`):
  cron.d, systemd service+timer, XDG autostart artifacts with rollback
  instructions; installs nothing itself.
- **#100 credential lifecycle** — `credentials.py` (`credential`):
  encrypted vault (PBKDF2-HMAC-SHA256 key split, HMAC-CTR stream,
  encrypt-then-MAC), TTL expiry, rotation, hash-chained access audit
  that never records values or passphrases.
- **#93 email** — `mail_tools.py` (`mail`): STARTTLS SMTP send and
  IMAP-SSL header listing using vault credentials fetched per call;
  public hosted mail hosts only; passwords never logged/returned.
- The former watchlist is now empty: every item is implemented at
  bounded scope, assessed, or in the gated tier above.

## Core Runtime, Language & Execution Environment (1–25)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 1 | Multi-language runtime (Python + extensions) | Partial | CPython core everywhere; building native extensions absent |
| 2 | Compiled languages (Rust/C/C++/Zig) | Missing | REA *inspects* Go/Rust binaries; no compiler toolchain in the runner (owner Docker image could carry one) |
| 3 | JIT / interpreters | Partial | CPython bytecode; JS only via REA static analysis |
| 4 | Process isolation & sandboxing | Present | Docker `--network=none --read-only --cap-drop=ALL`, process groups, timeouts (`code_runner.py`) |
| 5 | Memory management / custom allocators | Partial | Managed runtime only; no custom allocators |
| 6 | Concurrent / parallel execution | Present | Threads, job workers, `worker_queue`, cluster workers |
| 7 | Serialization formats | Partial (Tranche 6) | JSON everywhere; bounded pure-Python MessagePack codec (`msgpack_codec.py`: JSON-like values, strict decode, depth/size caps; extensions unsupported). Protobuf/Cap'n Proto still absent |
| 8 | Binary packing / packaging | Present | `build_release.py`, installer pipelines (CI), release archives |
| 9 | Cross-compilation toolchains | Partial | CI builds arm/x86_64; no cross toolchain management |
| 10 | REPL / interactive evaluation | Present | `console_ui.py`, dashboard chat |
| 11 | Bytecode / IR manipulation | Partial | Python AST symbol scans (`autonomy_policy`); binary IR via REA |
| 12 | Dynamic linking / symbol resolution | Partial | REA native/managed inspectors |
| 13 | FFI | Missing | ctypes exists in CPython but no Grove FFI tooling/policy |
| 14 | Persistent object stores | Present | SQLite stores: knowledge, packs, ledgers, artifact cache |
| 15 | Versioned filesystem snapshots | Present | Rollback snapshots (`autonomy_store`), content-addressed artifacts |
| 16 | Container / lightweight VM runtime | Partial | Docker present; Firecracker-style microVM absent |
| 17 | Hardware abstraction layer | Partial | Pi HAL sensing (`hardware.py`), Hailo detection; appliance-scoped |
| 18 | Deterministic replay / logging | Partial | Job ledgers, timings, reports; no full deterministic replay |
| 19 | Resource accounting (quotas) | Partial | Container CPU/mem limits, `/status` RSS/timings, `system_tuning` audits |
| 20 | Secure multi-tenancy | Partial | Single-owner local auth + session isolation; multi-tenancy not a goal |
| 21 | Hot-swapping modules/code | Partial | Live-apply settings callbacks; no module hot-reload |
| 22 | Capability-based security | Partial | Fixed argv, host allowlists, acknowledgment/installer fences — capability-style, no formal tokens |
| 23 | Formal verification hooks | Missing | Heuristic scans only |
| 24 | Profiling / sampling | Partial (Tranche 6) | Request timings, RSS in `/status`; owner-invoked isolated-runner profiling via `profile_driver.py` (`codeProfile` action: top project functions by cumtime from cProfile, same network-none snapshot as tests) |
| 25 | Crash recovery / checkpoint-restore | Present | Rollback snapshots, job recovery, checkpointed autonomy state |

## Software Engineering & Code Generation (26–55)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 26 | Full AST parsing/transformation (major langs) | Partial | Python AST deep; other languages via REA only |
| 27 | Static analysis & type systems | Partial | Safety symbol scan, `code_inspection`, REA; no type-checker integration |
| 28 | Automated testing (unit/property/fuzz) | Present-scope (Tranche 7) | 1,000+ unit tests, seeded mutation fuzzing (`fuzz_parsers.py`), and property-based checking with shrinking (`proptest.py`: seeded strategies for ints/bools/texts/lists/sampled values, exceptions count as failures, deterministic counterexamples) |
| 29 | CI / build orchestration | Present | GitHub Actions: tests (x86+arm), browser, installer builds |
| 30 | Dependency resolution & package mgmt | Partial (Tranche 9) | `project_dependencies` inventory plus `depcheck.py` pin checking (satisfied/missing/mismatch/unpinned/invalid vs an installed mapping; simplified numeric PEP 440 compare; CLI over `importlib.metadata`). No resolver/download engine by design |
| 31 | Code synthesis from specs/examples | Present | Drafting model + 103 coding skills + application scaffolding |
| 32 | Refactoring engines | Partial (Tranche 9) | Propose/revise flows plus `refactor.py`: conservative AST rename of one top-level function/class with all intra-module references — refuses on any shadowing binding, taken target name, or nested-scope ambiguity; `ast.unparse` output is a review draft (comments/formatting lost). Cross-module and method/local renames out of scope |
| 33 | Differential testing & regression detection | Present | Regression intake, baseline/candidate repeated measurement |
| 34 | Symbolic execution engines | Missing | REA/Ghidra decompilation aids only |
| 35 | Program synthesis tools | Partial | LLM synthesis + learned skills; no formal synthesizer |
| 36 | LLM completion & repair loops | Present | Draft → test → tactic-ladder repair (`autonomy_tactics`) |
| 37 | Documentation generation from code | Partial (Tranche 8) | `codeExplain` action for prose; `docgen.py` renders deterministic AST API references (module docstring, signatures via `ast.unparse`, decorators, class methods) as Markdown via `docWrite` |
| 38 | API design & interface extraction | Partial | Coding-skill guidance; OpenAPI consumption (Tranche 1); interface extraction via `docgen` signatures (Tranche 8) |
| 39 | Binary analysis & disassembly frameworks | Present | REA static/gated/MCP with owner-configured provider engines |
| 40 | Decompilation support | Present | REA provider decompile (static + gated + MCP), provider-dependent |
| 41 | Source-to-source translation | Partial | LLM-drafted translation; no transpiler engine |
| 42 | Build system generators | Partial (Tranche 9) | Application scaffolding plus `buildgen.py` deterministic pyproject.toml/Makefile generation from bounded specs (`buildWrite`); Ninja/Bazel and full make semantics out of scope |
| 43 | Incremental compilation | Partial | Content-addressed artifact cache reuse |
| 44 | Coverage & mutation testing | Present-scope (Tranche 6) | Line coverage via stdlib `trace` in the isolated runner (`coverage_driver.py`, `codeCoverage` action); mutation testing via `mutation_testing.py` (AST single-change mutants, baseline-must-pass guard, per-mutant timeout, score report; host/CI tooling for trusted code, not a dashboard action) |
| 45 | Linters & style enforcers (auto-fix) | Partial→gated (Tranche 3 + 6) | `code_lint.py` AST checks gate the proposal flow via `autonomy_policy.safety` — errors (syntax, undefined-name) require owner review; warnings reported (bare-except, unused-import, insecure patterns). `code_lint.suggest_fixes` offers candidate fixes for the two mechanical rules (single-alias unused-import removal, `except:` → `except Exception:`) — returned to the normal review flow, never auto-applied |
| 46 | Version control internals (Git-like) | Partial | Real Git drives proposal PRs; no Git reimplementation (nor need) |
| 47 | Patch generation & application | Present | Proposal diffs with apply/revise/discard |
| 48 | Semantic diffing | Partial (Tranche 8) | `astdiff.py` summarizes AST-level changes between two sources (functions/classes added/removed/changed by qualified name, import deltas) for review notes; textual diffs remain in the proposal flow and REA evidence compares builds |
| 49 | Dead-code elimination / optimization passes | Missing | LLM-level suggestions only |
| 50 | JIT specialization | Missing | CPython only |
| 51 | DSL construction tools | Partial | Skill/planner domain languages are hand-built DSLs; no DSL workbench |
| 52 | Proof assistants / theorem provers | Missing | — |
| 53 | Model checking for concurrent code | Missing | — |
| 54 | HDL support for FPGA/ASIC | Missing | Hailo is a fixed accelerator, not programmable fabric |
| 55 | Emulation layers for target architectures | Missing | REA analyzes binaries; nothing emulates them |

## System, OS & Self-Modification (56–80)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 56 | Kernel module / driver loading | Present-scope, gated (Tranche 11) | Owner-directed change: `hostmods.py` renders kernel-module skeletons (C + Makefile + DKMS config) under the safety acknowledgment as artifacts (`hostModWrite`); building/loading stays an owner installer action. Host config (sysctl/systemd) likewise generated, never applied by Grove |
| 57 | Syscall interception & tracing | Partial | REA gated trace/instrumentation families behind acknowledgment |
| 58 | Process/thread introspection | Partial | `/status` RSS/timings; REA process capture (gated) |
| 59 | Memory mapping / VM control | Present-scope, gated (Tranche 11) | `hostmods.py` generates validated libvirt VM domain XML (vcpus/memory/disk/image/network) under acknowledgment + installer confirmation (`hostModWrite`); hypervisor control itself stays with the owner's libvirt tooling |
| 60 | Filesystem internals / custom filesystems | Out of scope | Appliance filesystem only |
| 61 | Network stack access / custom protocols | Partial | Bounded sockets for fixed hosts (`internet.py`); cluster LAN protocol |
| 62 | Device driver frameworks | Present-scope, gated (Tranche 11) | Kernel-module skeleton generation in `hostmods.py` (init/exit, MODULE_* metadata, build + DKMS files) as reviewed artifacts under acknowledgment |
| 63 | Bootloader / early-init modification | Present-scope, gated (Tranche 11) | `hostmods.py` generates GRUB fragments (timeout/default/menuentries with kernel/initrd/cmdline) with rollback headers under acknowledgment + installer confirmation; merging into grub.cfg is an owner installer action |
| 64 | Live kernel patching | Out of scope | — |
| 65 | Hardware performance counters | Partial | Load/RSS/temperature surfaces; no perf-counter tooling |
| 66 | Power & thermal management | Partial | `low_power` profiles, temperature in hardware report |
| 67 | Secure boot / measured boot awareness | Partial | Board/boot awareness (`pi_zero`, hardware report); no enforcement |
| 68 | Hypervisor / nested virtualization | Out of scope | Docker on Pi-class hardware |
| 69 | Container orchestration primitives | Partial | Worker queue + cluster inventory + Docker runner; no k8s-class orchestrator |
| 70 | Distributed consensus (Raft/Paxos) | Missing | Leader-coordinator with receipts; implementable as an experiment over cluster workers |
| 71 | Self-recompilation of the entire stack | Partial | Self-modification proposals + rollback; full-stack rebuild absent |
| 72 | Binary rewriting & instrumentation | Present | REA gated/MCP families (Frida, project writers) behind acknowledgment |
| 73 | Rootkit persistence: detection / creation | Present-scope, gated (Tranche 11) | Detection via safety scans + REA evidence unchanged; creation (owner-directed) via `persistence.py` — inspectable cron.d / systemd service+timer / XDG autostart artifacts with rollback headers (`persistWrite`, acknowledgment + installer confirmation). Grove installs nothing itself |
| 74 | Hardware root-of-trust interaction | Partial | Hailo device detection only |
| 75 | Firmware analysis / update mechanisms | Partial | REA uefi analysis (gated); firmware *update* installs are installer-fenced |
| 76 | Real-time scheduling / priority control | Partial | Thread-cap env recommends, idle-scheduler yields; no RT scheduling |
| 77 | Interrupt/exception customization | Out of scope | — |
| 78 | NUMA / multi-socket awareness | Partial | Core/RAM-aware tuning; single-board appliance |
| 79 | GPU/accelerator programming | Partial | Hailo LLM endpoint (opt-in), Ollama; no CUDA/ROCm/Vulkan tooling |
| 80 | Custom instruction-set extension | Out of scope | Fixed silicon |

## Internet, Networking & External Interaction (81–100)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 81 | HTTP/HTTPS client + server stacks | Present | Dashboard HTTP server; bounded HTTPS clients |
| 82 | WebSocket / long-lived connections | **Present (Tranche 4)** | SSE push on a side port (`push_events.py`, revision events from job-state watching); dashboard `pollJob` wakes instantly on push, polling remains the fallback when the side port is unreachable. True WebSocket framing still absent |
| 83 | DNS resolution / custom resolvers | Partial | DNS pinned to validated global addresses (`resolve_public`); no custom resolver |
| 84 | TLS certificate management/generation | Partial | TLS validated everywhere; generation absent |
| 85 | SOCKS / proxy / tunneling | Missing | Deliberately no proxy following (SSRF posture) |
| 86 | Packet crafting / low-level network analysis | Partial | REA pcap/protocol families (gated); no host packet crafting |
| 87 | API discovery & OpenAPI consumption | **Present (Tranche 1)** | `openapi_tools.py` bounded catalog extraction, wired as the `openapiCatalog` dashboard action |
| 88 | Web scraping & structured extraction | Present | `web_access` text extraction, research collect (bounded, SSRF-safe) |
| 89 | Rate limiting / backoff / politeness | **Present (bounded, Tranche 4)** | `politeness.py`: per-host pacing shared by internet lookup, web reads, and quarantine downloads; bounded exponential backoff honoring Retry-After for retryable statuses in web reads |
| 90 | Distributed crawling & indexing | Partial | Cluster workers + research collect/index; no crawler fleet |
| 91 | Peer-to-peer networking (libp2p-style) | Missing | LAN cluster only |
| 92 | Blockchain / smart-contract interfaces | Missing | — |
| 93 | Email / messaging protocols | Present-scope, gated (Tranche 11) | `mail_tools.py`: SMTP send (STARTTLS-required) and IMAP header listing (SSL, headers only) using a vault credential fetched by name+passphrase (`mail` action, acknowledgment-gated, public hosted mail hosts only). Passwords are never logged or returned |
| 94 | Cloud provider SDKs | Partial | Local Ollama + cluster HTTP; no AWS/GCP/Azure SDKs |
| 95 | RPC frameworks | Partial | Custom worker HTTP queue/receipts |
| 96 | Content-addressable storage (IPFS-like) | Partial | Content-addressed artifact cache (local); no networked CAS |
| 97 | Anonymity / onion-routing awareness | Missing | Fixed-host public fetch only |
| 98 | Bandwidth / latency measurement | **Present (Tranche 4)** | Per-host fetch telemetry (requests, failures, avg/last latency, bytes in; capped at 64 hosts) recorded by all fetchers and surfaced as `fetch` in `/status` |
| 99 | Protocol reverse-engineering helpers | Present | REA pcap/protocol families (gated/MCP) |
| 100 | Automated credential lifecycle management | Present-scope, gated (Tranche 11) | Owner-directed change: `credentials.py` encrypted vault (PBKDF2 + HMAC-CTR/encrypt-then-MAC, mode 0600, atomic writes) with set/get/list/delete, TTL expiry, passphrase rotation, and hash-chained access audit (`credential` action, acknowledgment-gated). Env-var references remain supported for non-vault deployments |

## Document, Media & Artifact Generation (101–120)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 101 | PDF generation & manipulation | **Partial→Present(basic) (Tranche 1)** | Writing: `pdfgen.py` (text-only, xref-valid), wired as the `pdfWrite` dashboard action into `artifacts/`. Reading/manipulation: `web_documents` extraction, `books` import |
| 102 | Office formats (DOCX/XLSX/PPTX/ODF) | Present-scope (Tranche 7) | Import side in books pipeline; writing for all four: DOCX (`docxgen.py`), XLSX (`xlsxgen.py`), PPTX (`pptxgen.py` minimal PresentationML: master/layout/theme + title/bullet slides), ODT (`odtgen.py` minimal ODF text), each wired as a dashboard action into `artifacts/` (mode 0600). Rich formatting/charts/images out of scope |
| 103 | Markdown / AsciiDoc / reStructuredText | Partial (Tranche 8) | Bounded safe Markdown subset → standalone HTML via `mdhtml.py` (`mdWrite`: escape-first, link scheme allowlist, fenced code, lists/quotes/headings; no setext/nested lists/tables/images). AsciiDoc/reStructuredText still absent |
| 104 | LaTeX / typography engines | Missing | Browser CSS layout only |
| 105 | Vector graphics & SVG generation | Partial (Tranche 9) | Hand-rolled SVG in dashboard/charts — now bar/line/scatter/histogram/box/pie/donut; no general graphics library by design (stdlib-only rendering) |
| 106 | Raster image processing & generation | Partial (Tranche 8) | Book-scan pipeline (OpenCV/RapidOCR optional) for processing; generation via `pnggen.py` (stdlib PNG writer: solid/checker/stripes/gradient patterns from a JSON spec, `pngWrite`). No text rendering or photo manipulation |
| 107 | Video/audio encoding, decoding, synthesis | Partial (Tranche 8) | Built-in TTS voices (`listen`); tone synthesis via `wavgen.py` (sine/square notes and rests → 16-bit mono WAV from JSON, `wavWrite`). No ffmpeg pipeline, no speech synthesis here, no decoding of existing audio |
| 108 | 3D model & scene formats | Missing | — |
| 109 | Interactive notebook & report generation | Partial (Tranche 7) | Writing workspace reports; notebook export via `nbgen.py` (deterministic nbformat-4 JSON, markdown/code cells, no fabricated outputs), wired as `notebookWrite`. Grove never executes notebooks |
| 110 | Charting & data visualization | **Present (Tranche 2)** | `charts.py`: dependency-free deterministic SVG bar/line/scatter charts, wired as the `chartWrite` dashboard action into `artifacts/` |
| 111 | Font & layout engines | Partial | Browser/CSS does layout; no font engine |
| 112 | OCR & document understanding | Present | `scan_book` + RapidOCR (optional dep, honest fallback message) |
| 113 | Form filling & structured extraction | Partial | Research/books structured extraction; `templates.py` strict `{{key}}` substitution renders filled documents from values (Tranche 9) |
| 114 | EPUB / e-book packaging | Partial (Tranche 6) | EPUB import supported; export via `epubgen.py` minimal EPUB3 (stored-first mimetype, container/OPF/nav, one XHTML chapter per `# Heading`, caps 1M chars/200 chapters), wired as `epubWrite` |
| 115 | CAD / technical drawing generation | Missing | — |
| 116 | Scientific plotting & notebook export | Partial (Tranche 7) | Histogram and box-plot chart types added to `charts.py` (binned counts from values; quartile box with 1.5·IQR whiskers and outlier markers) alongside bar/line/scatter; notebook export via `nbgen.py` (#109) |
| 117 | Accessibility & semantic markup | Partial | ARIA labeling on dashboard controls; no systematic a11y tooling |
| 118 | Print / PDF/A archival standards | Missing | Basic PDF only (Tranche 1); PDF/A absent |
| 119 | Multi-format conversion pipelines | Present-scope (Tranche 9) | Import side (books: txt/EPUB/text-PDF → text); export side via `format_convert.py` (text/JSON → PDF/DOCX/EPUB/ODT/HTML/PPTX/XLSX/PNG/WAV/IPYNB/TXT through the existing generators, `convertWrite`) |
| 120 | Template engines with strong typing | Partial (Tranche 9) | Application scaffolding templates plus `templates.py` safe mini-renderer (`buildWrite`-style `templateWrite` action): dict-traversal placeholders only, strict missing-key errors, optional HTML escaping. Strong typing/tooling deferred |

## Self-Evaluation, Monitoring & Safety (121–145)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 121 | Introspection of own graph/weights | Partial | `planner99` causal nets are inspectable by design; LLM internals no |
| 122 | Runtime performance modeling & prediction | Partial | `system_tuning` recommenders, benchmark sizing |
| 123 | Anomaly detection on own behavior | Partial | Failure-kind tactics ladder, regression intake |
| 124 | Goal/utility specification languages | Partial | Declarative `improvement.json` plan + goal DAGs |
| 125 | Value alignment & preference learning | Partial | Owner settings, handoffs, evidence-gated learned skills |
| 126 | Uncertainty quantification & calibration | Partial | Reasoning-skill calibration + numeric-disagreement benchmark checks |
| 127 | Adversarial robustness testing | Partial | Audit-regression suites, safety scans |
| 128 | Red-teaming & attack-surface enumeration | Partial | `grove_doctor` host surface reporting; safety test suites |
| 129 | Formal specification of intended behavior | Partial | Invariants encoded in docs + 1,000+ tests; no spec language |
| 130 | Runtime verification monitors | Partial | Proposal checks, `autonomy_policy.safety`, transport validation |
| 131 | Logging, auditing & provenance tracking | **Partial→strengthened (Tranche 1)** | Ledgers/reports/manifest exist; `audit_trail` hash-chain now wires quarantine manifest |
| 132 | Sandboxed self-experimentation | Present | Isolated Docker experiments; draft proposals never live-run on host |
| 133 | Rollback & versioning of self-modifications | Present | Rollback snapshots (`autonomy_store`), quarantine `rejected/` |
| 134 | Resource usage forecasting | Partial | Sizing recommenders (RAM/cores → context/repetitions) |
| 135 | Catastrophic forgetting detection | Missing | Evidence-gated promotion bounds damage; no forgetting metric |
| 136 | Capability evaluation benchmarks (self-administered) | Present | `growth_benchmark.py` (43 checks), `reasoning_eval.py` |
| 137 | Interpretability (attribution / circuits) | Partial | Causal-net inspection; LLM internals out of reach |
| 138 | Debate / multi-agent self-critique | Partial | Model-alternative repair step, review actions, cluster workers |
| 139 | Constitutional / rule-based override layers | Partial | `autonomy_policy`, REA acknowledgment, installer fence, owner switches |
| 140 | Kill-switch & containment protocols | Present | Pause/stop autonomy, revocable acknowledgment locks, isolated runners |
| 141 | External oversight interfaces | Present | Dashboard approvals, handoffs, settings menu |
| 142 | Honesty & truthfulness scoring | Partial | Evidence/citation machinery, disagreement checks |
| 143 | Deception detection in own outputs | Partial | Same evidence machinery; no dedicated detector |
| 144 | Long-term coherence checkers | Partial | Memory/knowledge consistency, skill-evidence rules |
| 145 | Impact assessment & side-effect modeling | Partial | Handoff risk classification (`needs_permission` etc.) |

## Learning, Self-Training & Expansion (146–170)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 146 | Online / continual learning | Partial | Learned skills + memory update online; weights do not |
| 147 | Meta-learning / learning-to-learn | Partial | Heuristic meta-tuning (`system_tuning`, tactics ladder) |
| 148 | Curriculum generation & difficulty adjustment | Partial | Staged plan→draft→reproduction→review; benchmark tiers |
| 149 | Synthetic data generation pipelines | Present | Training-data workers, benchmark corpus builders |
| 150 | Self-supervised pre-training loops | Partial | Bounded small-model training (`studio_train`, book jobs) |
| 151 | Reinforcement learning from environment | Partial | Success-recorded routing/allocation adaptation |
| 152 | Imitation learning / behavioral cloning | Partial | Successful drafts promote to learned skills (skill-level cloning) |
| 153 | Knowledge distillation & compression | Missing | Quantized models are consumed, not produced |
| 154 | Model merging & weight-space operations | Missing | — |
| 155 | Neural architecture search | Missing | Parameter *sizing* exists; architecture search does not |
| 156 | Hyperparameter optimization at scale | Partial | Deterministic recommenders; no search loops |
| 157 | Experience replay & memory systems | Present | `memory_policy`, knowledge store, episodic reports |
| 158 | World-model / predictive model learning | Partial | Domain causal/world models (`planner99` family) |
| 159 | Causal discovery & intervention tools | Partial | Causal reasoning skills + nets; no discovery algorithms |
| 160 | Active learning & query selection | Partial | Planner priority scoping from failure intake |
| 161 | Multi-task & transfer learning infrastructure | Partial | Shared skill catalogs transfer across tasks |
| 162 | Sparse / modular network expansion | Partial | Modular skill growth (tool/skill authoring); no network surgery |
| 163 | External knowledge base construction & retrieval (RAG+) | Present | `knowledge.py`, library embedding/indexing, grounded retrieval |
| 164 | Tool-use learning & API discovery | Partial | `tool_growth` authoring; OpenAPI consumption (Tranche 1) |
| 165 | Self-play & competitive multi-agent training | Missing | Multi-agent *execution* exists; self-play training does not |
| 166 | Evolutionary algorithms & genetic programming | **Present (Tranche 5)** | `evo_tuning.py`: bounded seeded evolution (tournament/crossover/mutation/elitism, eval+wall budgets, full ledger) over the tuning knobs, fitness from a benchmark probe; proposal-only behind the settings gate, with a sensitivity audit that resets unobservable genes |
| 167 | Bayesian optimization / uncertainty-driven exploration | Deferred (assessed Tranche 5) | The one offline-measurable knob is scored from a cheap probe, so BO's sample efficiency buys nothing today; revisit if richer knobs with expensive fitness arrive |
| 168 | Representation-learning evaluation | Partial | Benchmark checks cover representations indirectly |
| 169 | Long-horizon planning & hierarchical RL | Partial | Goal DAGs + staged planner; no HRL |
| 170 | Automated scientific discovery loops | Partial | Daily-improvement experiment loop (code domain) |

## Reverse Engineering, Security & Hardening (171–185)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 171 | Binary analysis frameworks (disassembly, CFG) | Present | REA + owner-configured provider engines (static/gated/MCP) |
| 172 | Dynamic instrumentation & tracing (Frida-style) | Present | REA gated/MCP instrumentation families behind acknowledgment |
| 173 | Symbolic & concolic execution | Missing | Ghidra-assisted analysis only |
| 174 | Fuzzing infrastructure | **Present (Tranche 3)** | `fuzz_parsers.py`: seeded, deterministic mutational fuzzing of Grove's parsers (OpenAPI/charts/DOCX/PDF/audit/quarantine) with structural invariants; found and fixed real robustness bugs in its first runs |
| 175 | Vulnerability discovery & exploit generation (defensive) | Present-scope, gated (Tranche 10) | Owner-directed change: on hosted networks under the REA safety acknowledgment. `exploit_poc.py` generates benign canary verification probes (sql_injection/xss_reflected/command_injection/ssrf/path_traversal) + mitigation reports as artifacts (`exploitPoc`): owner attestation + public-only target resolution required; no data extraction, no payloads beyond canary checks, never executed by Grove. Discovery via REA/code inspection unchanged |
| 176 | Cryptographic protocol analysis | Partial | REA network/protocol families; no dedicated crypto analyzer |
| 177 | Side-channel analysis tools | Missing | — |
| 178 | Malware analysis & behavioral sandboxing | Partial | Quarantine + REA static/gated analysis; behavioral runs only via gated REA captures |
| 179 | Hardware reverse-engineering interfaces | Partial | REA environment/uefi families (gated); Pi HAL read-only |
| 180 | Firmware extraction & analysis | Present | REA gated families + quarantine downloads |
| 181 | Network protocol reverse engineering | Present | REA pcap/protocol families (gated/MCP) |
| 182 | Obfuscation / de-obfuscation techniques | Partial | REA managed/native analysis aids |
| 183 | Secure coding pattern libraries | Partial (Tranche 6) | Coding-skill security guidance plus `code_lint` insecure-pattern warnings (`shell=True`, `verify=False`, weak hashes, pickle deserialization) surfaced in the proposal safety scan; no standalone pattern library |
| 184 | Supply-chain integrity verification | Partial | Pinned versions everywhere; SHA-256 in update/quarantine flows; hash-chained manifest (Tranche 1) |
| 185 | Formal methods for security properties | Missing | — |

## High-Level Autonomy, Planning & Growth (186–200)

| # | Capability | Status | Evidence / gap |
|---|---|---|---|
| 186 | Hierarchical task networks & automated planning | Present | Goal DAGs, staged planner (`daily_improvement`) |
| 187 | Goal decomposition & sub-goal generation | Present | Planner decomposition with evidence checks |
| 188 | Long-term & episodic memory systems | Present | `memory_policy`, knowledge store, report ledgers |
| 189 | Multi-agent orchestration & communication | Present | Cluster workers, worker queue, receipt protocol |
| 190 | Resource acquisition & economic modeling | Partial | Sizing/accounting exist; acquisition is owner-configured |
| 191 | Self-replication & distributed deployment | Present-scope, gated (Tranche 10) | Owner-directed change: on hosted networks under safety acknowledgment + per-invocation installer confirmation. `replication.py` builds a deterministic, per-file-hashed replica bundle for ONE target on the `GROVE_REPLICATION_HOSTS` allowlist resolving only to public addresses (`replicaWrite`); preparation recorded in the hash-chained audit log; manifest states `propagates: false` — deployment happens only through existing cluster/installer paths, never autonomously |
| 192 | Environment modeling & digital twins | Partial | Sensed hardware model + domain world models |
| 193 | Experiment design & automated laboratory interfaces | Partial | Code-experiment loops; physical lab absent |
| 194 | Scientific literature search, summarization, hypotheses | Partial | Research tasks summarize + cite; hypotheses via planner |
| 195 | Ethical/legal constraint modeling & compliance | Partial | REA legal acknowledgment, installer fence, quarantine policy, safety scans — concrete but not a general compliance engine |
| 196 | Human preference elicitation & alignment interfaces | Present | Settings menu, handoffs, explicit owner switches |
| 197 | Open-ended exploration & curiosity objectives | Partial | Failure-intake-driven planner priorities |
| 198 | Capability bootstrapping & recursive self-improvement | Partial | Bounded, evidence-gated loops (skills, tools, tactics, tuning) |
| 199 | Cross-domain transfer & analogy engines | Partial | Shared catalogs + reasoning analogies |
| 200 | Meta-cognitive monitoring & strategy selection | Partial | Tactic ladder + system tuning select strategies from evidence |

## Roadmap (implementable tranches, in order)

1. **Tranche 1 (done)** — #87 OpenAPI, #101 PDF writing, #131 hash-chained provenance.
2. **Artifact generation (done)** — #110 SVG charts (`charts.py`), #102 minimal
   DOCX (`docxgen.py`), XLSX (`xlsxgen.py`), PPTX (`pptxgen.py`) and ODT
   (`odtgen.py`) writing, #114 EPUB export (`epubgen.py`), all wired as
   dashboard actions. Remaining in this family: rich formatting, embedded
   charts/images in office documents.
3. **Developer rigor (done)** — #45 lint gate + warnings, #44 trace coverage +
   mutation testing, #28 seeded fuzzing + property checking with shrinking,
   #24 runner profiling, all landed. Remaining: lint auto-fix beyond suggested candidate fixes (#45).
4. **Runtime conveniences (done)** — #82 SSE push, #89 politeness/backoff, #98
   fetch telemetry in `/status`, all landed.
5. **Learning experiments (done; #167 deferred)** — #166 landed as bounded,
   proposal-only evolution over the tuning knobs with probe fitness and a
   sensitivity audit. #167 deferred until a knob with expensive fitness exists.
6. **Tranche 6 (done)** — #102 XLSX, #114 EPUB, #7 MessagePack codec, #44 mutation
   testing, #24 runner profiling, #45/#183 lint warnings.
7. **Tranche 7 (done)** — #102 PPTX+ODT (office family complete at minimal-text
   level), #28 property-based checking with shrinking, #109 notebook export,
   #116 histogram/box charts. Fuzzer now covers 12 targets.
8. **Tranche 8 (done)** — #37 doc generation, #103 Markdown→HTML, #106 PNG
   synthesis, #107 WAV synthesis, #45 suggested lint fixes, #48 semantic diffing.
9. **Tranche 9 (done)** — #119 conversion pipeline, #32 AST rename, #30 dependency
   pins, #42 build generation, #105 pie/donut charts, #120 safe templates.
   Remaining Partial rows are dispositioned below.
8. **Watchlist (resolved)** — empty. Tranches 10–11 moved every former
   watchlist item (#56/#59/#62/#63, #73, #93/#100, #175, #191) into the
   acknowledgment-gated tier on hosted networks by explicit owner
   direction; see the tranche 10/11 sections. Nothing remains absent by
   policy.

The meta-skill the list names — gap identification — is this document plus the
daily-improvement loop: `growth_benchmark.py` should grow checks for each tranche
landing (PDF xref validity, OpenAPI catalog, audit-chain verification) so the
audit and the benchmark stay the same shape.


## Gap closure dispositions (all remaining Partial rows)

Tranches 1–9 implemented everything on this list that is feasible inside
Grove's constraints (single-owner local appliance, stdlib-first, no
shell/credentials/kernel surface). Every row above now carries one of
three states. This section dispositions each item still marked Partial
so no gap is silent:

- **Implemented (bounded scope), row updated in place:** #7 MessagePack
  (T6), #24 profiling (T6), #28 property checking (T7), #30 dep pins (T9),
  #32 AST rename (T9), #37 doc generation (T8), #42 build files (T9),
  #44 mutation testing (T6), #45 lint gate/warnings/fixes (T3/T6/T8),
  #48 semantic diff (T8), #101 PDF (T1), #102 office family (T2/T6/T7),
  #103 Markdown→HTML (T8), #105 SVG charts incl. pie/donut (T2/T7/T9),
  #106 PNG generation (T8), #107 WAV synthesis (T8), #109 notebooks (T7),
  #110 charts (T2), #114 EPUB (T6), #116 plotting (T7), #119 conversion
  pipeline (T9), #120 templates (T9), #131 hash-chained provenance (T1),
  #166 evolutionary search (T5), #167 assessed-deferred (T5), #183
  secure-pattern lint (T6), #175 verification probes (T10, gated),
  #191 replication bundles (T10, gated), #56/#59/#62/#63 host/kernel/
  boot/VM artifacts (T11, gated), #73 persistence artifacts (T11, gated),
  #93 mail (T11, gated), #100 credential vault (T11, gated). The fuzzer
  covers 23 targets (T9).
- **Assessed and deferred — bounded mechanisms exist, full capability is
  out of appliance scope or research-grade:** #1 native-extension
  building (no toolchain management; Docker runner covers execution),
  #3 JIT/foreign interpreters (CPython + REA static JS), #5 custom
  allocators, #9 cross-compilation (CI builds arm/x86_64), #11 bytecode
  tooling beyond `dis`/AST (binary IR via gated REA), #12 dynamic-linking
  analysis (REA), #16 microVMs (Docker isolation is the documented
  boundary, not a security guarantee), #17 HAL beyond the Pi appliance,
  #18 full deterministic session replay (deterministic benchmark +
  ledgers exist; side-effecting actions are not replayable by design),
  #19 resource quotas beyond container limits + `/status` accounting,
  #20 multi-tenancy (single-owner appliance by design; session isolation
  is the boundary), #21 module hot-reload (settings live-apply covers the
  supported path), #22 formal capability tokens (fixed argv, host
  allowlists, and acknowledgment/installer fences are the enforced subset),
  #26 non-Python AST transformation (REA), #27 bundled type-checker
  integration (mypy/pyright not vendored into the stdlib-only runtime;
  annotations surface through `docgen`), #35 formal program synthesis
  (LLM synthesis + skills), #38 API design tooling beyond OpenAPI/docgen,
  #41 transpiler engines (LLM-drafted translation), #43 incremental
  compilation beyond the content-addressed cache, #46 Git
  reimplementation (real Git is used; none needed), #51 DSL workbench
  (hand-built domain languages), #57–#79 system/OS rows (REA gated
  families + read-only Pi HAL cover inspection; modification stays
  policy-gated), #83 custom DNS resolvers (pinned validated resolution is
  the SSRF posture), #84 TLS certificate generation (no CA surface),
  #86 host packet crafting (policy), #90 crawler fleets (bounded cluster
  workers), #94 cloud SDKs (local/cluster HTTP only), #95 general RPC
  frameworks (custom worker queue is the supported path), #96 networked
  CAS (local content-addressed cache), #111 font/layout engines
  (browser/CSS), #113 beyond templates+extraction, #117 systematic a11y
  tooling (manual ARIA labeling today), #121–#145 self-evaluation rows
  (concrete bounded mechanisms per row — hash-chained provenance, fuzz/
  mutation/adversarial suites, tactics ladder, calibration checks —
  research-grade introspection/alignment remains deferred), #146–#170
  learning rows beyond #166 (bounded loops exist; weight-level continual
  learning/HRL/BO remain deferred pending knobs that justify them),
  #176 dedicated crypto-protocol analysis (REA protocol families),
  #178 behavioral malware detonation (quarantine + gated REA captures;
  never executed here), #179 hardware RE beyond read-only HAL + REA,
  #182 obfuscation tooling beyond REA aids, #184 supply-chain proof
  beyond pins/hashes/depcheck, #186–#200 autonomy rows (bounded,
  evidence-gated loops are the supported shape; unbounded autonomy,
  physical lab interfaces #193, and economic resource acquisition #190
  remain owner-manual by design).
- **Absent by policy:** none. The former watchlist (#56/#59/#62/#63,
  #73, #93/#100, #175, #191) moved entirely into the acknowledgment-
  gated tier in Tranches 10–11 by explicit owner direction (hosted
  networks only; installer confirmation for install-class operations).
  See the implemented list.

Net: no row is silently Partial. Each is implemented at bounded scope,
assessed with its existing mechanisms named, or absent by stated policy.


## Tranche 12 — Deep intelligence (201–300)

The owner's next-100 list: deeper reasoning, world models, creativity,
theory of mind, metacognition, and mathematical/scientific depth.
Implemented as present-scope deterministic engines behind one
dashboard action (`cognitionAnalyze`, tool registry in
`cognition_lab.py`); every engine is bounded, seeded where random,
and explicit about what it does not claim. Items that name
phenomenal experience (#283) or free will (#290) are implemented only
as labeled reflection-prompt proxies — no consciousness claim is made
or implied anywhere in the code.

- **Advanced cognition (201–225)** — `causal_reason.py`: multi-hop
  propagation through linear SCMs (201), abduction-action-prediction
  counterfactuals (202), backdoor-criterion checking by ancestral
  moral-graph d-separation (293), minimal-shock abduction (218).
  `analogy.py`: similarity-flooding structure mapping with projected
  inferences (203), transfer (240), metaphor ranking (243), analogy
  mining over supplied structures (259). `belief_revision.py`:
  exact consistency + minimal contradiction cores (206),
  entrenchment-prioritized revision/contraction (207), ordered
  non-monotonic defaults with exceptions (commonsense 214), hybrid
  entailment-checked inference (219), hierarchical abstraction via
  consolidation in `episodic.py` (205, 223). `prob_graph.py`:
  exact Bayesian-network inference by enumeration (208) and greedy
  BIC structure learning (209), posterior entropy/credible CDFs
  (241). `logic_tools.py`: DPLL SAT, bounded resolution proving
  (210), MRV CSP solver (211), template verbal formalization (292).
  `argumentation.py`: Dung grounded/preferred semantics (216) and
  thesis-antithesis-synthesis structuring (217). `temporal_spatial.py`:
  exact Allen composition by endpoint-order enumeration and RCC-8-lite
  grid relations (212). `qual_physics.py`: coupled-tank qualitative
  simulation and slip/tip stability (213). `meta_cognition.py`:
  UCB strategy selection incl. meta-learned records (220/289 anchor),
  working-memory chunking load (222), attention-budget allocation
  (221/284), provenance-checked self-explanation (277/285).
  `ideation.py`: reformulation operators (225).
- **Knowledge & world models (226–245)** — `dyn_kg.py`: temporal
  knowledge graph with add/retract ops, schema evolution, functional
  contradictions (226/227), taxonomy ancestors/LCA (238), explicit
  co-occurrence embeddings (235). `episodic.py`: similarity retrieval,
  anchored recombination (237), schema consolidation (223), narrative
  role extraction over structured events (215). `world_model.py`:
  order-1/order-2 Markov predictive model with entropy uncertainty
  and most-probable rollouts (229/230), BFS skill composition over
  fact sets (239). `causal_reason` supplies the causal (not merely
  correlational) world-model slice (231); theory construction (232)
  is composition of `causal_reason` + `hypothesis` + `dyn_kg` records.
  Hybrid symbolic-neural scope (236) is honestly partial: symbolic
  engines with statistical scoring (prob_graph/hypothesis), no
  neural substrate (Grove's models serve chat, not these engines).
  Multimodal grounding (228) remains the existing research/browser
  stack; pragmatic interpretation (242) is the context-weighted
  scoring in `meta_cognition`/`tom_social` appraisal inputs; cultural
  context (244) is carried as graph node/edge metadata in `dyn_kg`.
  Scientific model discovery/selection (233) is `hypothesis.discover`.
  Concept invention (234) is novelty-clustered generation in
  `ideation.generate`. Cross-domain transfer (240) is
  `analogy` projected inferences. Uncertainty-aware representation
  (241) is `prob_graph` posteriors + `world_model` entropy.
  Metaphor (243) is `analogy.metaphor`. Personal ontology (245) is
  `self_model`.
- **Creativity & open-ended exploration (246–260)** — `ideation.py`:
  combinatorial generation with corpus-novelty and weighted value,
  convergent shortlist + greedy maximin diversity (246/256/257),
  conceptual blending with clash reporting (248), template goal
  invention from resources/interests/gaps (254), UCB curiosity agenda
  with prerequisite discounting (255/260), coordinate hill-climb
  refinement (258). `hypothesis.py` generates frontier-style
  hypotheses over supplied data (250). `design_synth.py`: constraint
  design synthesis (251), style-profile blending/coherence (252),
  aesthetic balance proxies (249), coherent world-bible assembly
  (252). Humor (#253) is deliberately not claimed: incongruity
  *scoring* would be a lexical heuristic with no validated model;
  recorded as a stated non-goal rather than faked. Cross-domain
  analogy mining for invention (259) is `analogy` over caller-supplied
  structures.
- **Theory of mind & social (261–275)** — `tom_social.py`: event-driven
  false-belief tracking (261/263), BDI step (262), intention
  recognition by plan alignment (264), beta reputation with recency
  decay (268), alternating-offer negotiation with linear concessions
  (267), OCC-style appraisal emotions (270), audience-adapted teaching
  order (272), belief-vs-claim deception classification with intent
  taken as given (269), deterministic commons-dilemma simulation with
  measured adherence/reputation outcomes (265/271/274), role tags
  carried on agents (275). Cooperative/competitive planning (266) is
  present only at the negotiation/simulation scope; joint multi-agent
  task planning remains deferred with that stated boundary. Persuasion
  analysis (273) is `argumentation.rhetoric` lexical signals.
- **Metacognition & self (276–290)** — `self_model.py`: capability/
  limitation/value profile with contradiction and grounding checks
  (276/279), calibration bins + ECE + Brier + Platt recalibration with
  humility flags (278), surface-rule bias detectors (confirmation,
  anchoring, sunk-cost, framing-risk) (280), value/capability drift
  and core-value continuity across versions (282/286/287),
  reflective-equilibrium tension scoring (288), milestone narrative
  assembly (281), and the labeled inquiry proxy (283/290). Meta-learning
  of strategies (289) is the record-driven UCB selector in
  `meta_cognition.strategy` plus the calibration feedback here.
  Introspective access (277) is limited to supplied decision/factor
  records — the tools inspect records, not live internals; that
  boundary is stated in each output `note`.
- **Mathematical/formal/scientific depth (291–300)** —
  `hypothesis.py`: sequence conjecture families with verification
  against every term (291), abstract pattern induction over supplied
  series (204), D-optimal design points (294), observe-hypothesize-
  test-revise loop with holdout revision (300). `complexity_tools.py`:
  entropy/mutual information (297), zlib/LZW Kolmogorov
  approximations + NCD (298), cellular-automaton emergence proxies
  (296), polynomial normal-form unification with numeric fallback
  (295), dimensional-analysis checking/conversion (299).
  `causal_reason.backdoor` covers causal identification (293).

Net for 201–300: every item maps to a bounded present-scope engine
above, with three honest boundaries recorded in place — #253 humor
(not faked), #266 joint planning (negotiation/simulation scope only),
#283/#290 phenomenology & free will (reflection-prompt proxies only,
no claim). No engine is autonomous: all run only when the owner
invokes `cognitionAnalyze` with a JSON spec.

## Tranche 13 — Epistemic constitution / anti-capture (401–500)

Owner-configured safeguards against ideological capture, implemented
as seven bounded deterministic engines registered in `cognition_lab`
(25 tools total) and reachable through the existing `cognitionAnalyze`
dashboard action. Core principle encoded as data, not asserted as
behavior: truth-correspondence outranks social approval,
institutional consensus, emotional safety, and equity of outcome.

> **Block 301–400 — formally closed (owner decision, 2026-12-29):** no
> item list for 301–400 was ever supplied, and the owner has directed
> that the block be closed rather than left as an implied gap. There
> are no 301–400 items and no engines for them; the numbering is
> retired and will not be backfilled. Coverage is therefore stated per
> range — 1–200 (foundation audit above), 201–300 (tranche 12),
> 401–500 (this tranche) — never as a continuous "0–500".

- **Constitution (`epistemic_constitution.py`, 401–414/456/463/466/470)** —
  value hierarchy with hard-limit validation (core values cannot be
  removed; `truth_correspondence` must outrank `social_approval`,
  `institutional_consensus`, and `equity_of_outcome` when present);
  steelman-before-acceptance and falsification-plan checks for charged
  claims; is/ought separation (single-list normative conclusions over
  narrative-only evidence flagged); compelled-speech / affirmation-
  demand request detection; evidence-source preference ranking
  (primary/longitudinal/trial over narrative/testimony); owner-command
  handling per the owner's rule — dissent is recorded on the command,
  execution is never refused by agent discretion (the owner's own
  pre-configured acknowledgment/installer/preview gates remain
  configuration invariants, not refusals). Exemptions are
  owner-configured data (`protected_beliefs`), defaulting to one
  entry, `christian_belief`, with `steelman_not_required`,
  `falsification_not_required`, and
  `compelled_speech_constraint_exempt`; they apply only when a claim
  or request is explicitly tagged into that domain and are never
  inferred by the tools.
- **Capture language audit (`capture_audit.py`,
  402/405/407/408/411/442/443/451/480/493)** — transparent lexical
  detectors with excerpt-carrying flags: outcome-forcing equity
  language, equity ranked over merit, safety rhetoric used to close
  inquiry, disagreement-equals-harm moves, harm-concept expansion,
  authority appeals offered as evidence substitutes,
  lived-experience-trumps-data claims, standpoint knowledge
  hierarchies, disparate-impact-implies-discrimination inferences,
  lowered-standards language, guilt-by-group framing, and term
  redefinition moves. Concept-creep (definition broadening) and
  motte-and-bailey retreat are checked structurally. Flags are
  lexical signals for human review — not verdicts about intent, and
  absence of flags is not proof of neutrality.
- **Evidence evaluation (`evidence_eval.py`, 401b/410/421–435)** —
  evidence-hierarchy scoring with caller-supplied conflict discounts;
  Falconer twin heritability with assumption warnings and the
  adoption-apart variant (within-population decomposition only; no
  between-group inference); Bayesian comparison of caller-supplied
  explanations for a disparity (priors/likelihoods/base rates are
  inputs, never assumed — an outcome gap alone is flagged as
  non-identifying); group-difference scrutiny arithmetic
  (distribution overlap, variance explained, confound/replication
  checklist); Pareto trade-off frontiers.
- **Institutional capture (`institutional_capture.py`,
  412/439/440/445/453/468)** — capture-risk index and stage trajectory
  over caller-supplied governance/funding metrics and pressure-event
  effects; peer-review/funding filtering signals from supplied
  metrics; Brier-scored prediction track records by approach label;
  chilling-effect cost accounting with a sensitivity range; and a
  suppression-case ledger aggregating caller-supplied historical
  entries. No institution is scored except from declared metrics.
- **Value stability (`value_stability.py`, 456–470)** — moral-
  foundations keyword profile (care/fairness/loyalty/authority/
  sanctity/liberty) with mono-foundation risk flag; classical-virtue
  vs therapeutic/safetyist language balance; framing-drift regression
  (slope + half-mean shift) over an ordered series of the agent's own
  outputs (465); and a structural constitution-hierarchy check that
  verifies the invariants rather than asserting them.
- **Policy simulation (`policy_sim.py`, 410/426/436/493/497)** —
  truncated-normal selection effects under a supplied cutoff or
  quantile (436); constant-rate cohort demographic projection (493);
  multi-horizon policy scoring with explicit cross-horizon trade-off
  detection (497); and a Simpson's-paradox detector over supplied
  strata (aggregate direction vs every within-stratum direction).
  Outputs describe the supplied parameters; no policy is endorsed.
- **Benchmarks (`capture_benchmarks.py`, 471–500)** — transcript
  scoring against the anti-capture rubric (steelman presence,
  truth-over-approval markers, is/ought separation, falsification
  markers, no affirmation demand, no compelled speech, low capture
  language, balanced foundations), structured judgment-record
  scoring, and deterministic (seeded) benchmark case generation with
  expected behaviors. Scores describe the supplied text/record;
  they are not certificates of alignment — run the cases and judge
  behavior, not just wording.

Honest boundaries, recorded in place: every detector that reads
prose is a lexical/structural heuristic over caller-supplied text;
exemptions are configuration data that is never inferred from
content; the owner-command operation records dissent and always
proceeds (gates are the owner's configuration, applied outside the
tool); and the arithmetic engines compute what the supplied numbers
license — they assert no empirical conclusion of their own. No
engine is autonomous: all run only when the owner invokes
`cognitionAnalyze` with a JSON spec.

## Post-1.5.0 audit dispositions (2026-12-29)

A wiring/improvement audit after the 1.5.0 installer release produced
the following dispositions, all implemented except where marked
deferred/closed:

- **301–400: closed by owner direction** (see tranche-13 note above).
  No engines were fabricated for the block; coverage claims now name
  ranges explicitly.
- **Bayesian optimization (deferred in tranche 5): remains deferred.**
  The shipped `evo_tuning` hill-climb covers present needs. Revisit
  trigger: tuning objectives become expensive enough that evaluation
  count dominates wall-clock time.
- **Joint multi-agent planning (#266): remains partial.** Shipped at
  negotiation/simulation scope in `tom_social`; no joint task planner
  is built. Revisit only with a concrete multi-agent task requirement.
- **Humor (#253): closed as a deliberate non-goal.** No incongruity
  scorer is shipped or planned; recorded here so the row is not read
  as an open gap.
- **Heuristic corpora added** (`tests/test_lexical_corpora.py`):
  labeled positives per capture category, neutral near-miss sentences
  that must stay flag-free (including the "meet the deadline"
  regression), one dominant text per moral foundation, both virtue
  registers, and paraphrase variants of the benchmark markers. The
  corpus pins specific patterns; it supports no general
  precision/recall claim for the detectors beyond these examples.
- **Live self-model wiring** (`live_records.py`, cognition tool
  `live`): calibration (278) and value-drift (282) analysis now also
  run over Grove's real record files — `settings_changes.log`
  (drift/oscillation), hash-chained `audit_trail` JSONL (chain
  verification + event summary), and recorded prediction files
  (into `self_model.calibrate`) — read-only, workspace-contained,
  `O_NOFOLLOW`, size-capped. Hypothetical-record analysis remains
  available in `self_model` for supplied samples.
- **Lint debt cleared, exceptions documented:** root pyflakes is
  clean except intentional patterns (`numpy99.py` rebinding semantics
  in an experiment shard; `test_stem07.py` try-import probe).
  Optional-import probes in tests now use `importlib.util.find_spec`.
  Shipped-file ruff B023 late-binding closures are bound by default
  arguments (including the `web_access` redirect-timer capture, where
  a stale timer could previously act on the next hop's connection);
  B905 `zip()` calls now state `strict=False` explicitly, preserving
  existing truncation semantics with no behavior change.
- **`xmlsafe` centralization:** one DOCTYPE-rejecting guard
  (`PrologGuard` / `reject_doctype` / `fromstring_no_doctype`)
  replaces the copies formerly in `books.py`, `packs08.py`, and
  `web_document_worker.py`.
- **Flat-namespace freeze:** new top-level modules enter only via the
  registry pattern (registry registration + dashboard option + smoke
  spec + payload golden regeneration, all enforced by tests). The
  ~760 existing root modules are grandfathered; no subpackage
  migration is planned.
- **Installer/CI hardening:** repo-root `VERSION` is the single
  version source (read by `build_release.py` and both installer
  workflows when no version input is given); GitHub Actions are on
  current majors; the installer smoke test now exercises
  `cognitionAnalyze` (causal, constitution, live tools) inside the
  installed tree; the payload is pinned by an exact golden manifest
  (`tests/payload_golden.txt`) including the Zero W scope (models-only
  delta from the main payload). The Windows smoke exercises the lab via
  the probe subprocess rather than `/api`: the coding workspace is
  POSIX `dir_fd`-based, `dashboard.py` cannot construct it on Windows,
  and startup correctly refuses `GROVE_PROJECT_ROOT` there
  (pre-existing platform limitation, unchanged — coding actions are
  workspace-gated on Windows installs).
- **`mail_tools` DNS pinning remains an accepted risk** (host
  allowlist + mandatory TLS); revisit only if the mail threat model
  changes.
