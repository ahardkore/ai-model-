# Audit: Interpretable Context Methodology for Grove

**Audited 2027-01-01 against Grove 1.8.4** (branch `arena/14e31a63-ai-model`).
Four repositories by Jake Van Clief / RinDig, all MIT-licensed:

| Repository | Last push | Size | Role |
|---|---|---|---|
| [Interpretable-Context-Methodology](https://github.com/RinDig/Interpretable-Context-Methodology) | 2026-10-06 | 400 KB | Method specification (`_core/CONVENTIONS.md`), 15 patterns, 4 example workspaces |
| [icm-architect](https://github.com/RinDig/icm-architect) | 2026-10-24 | 91 KB | `SKILL.md` builder/restructurer, 15 templates, 4 standard-library Python tools |
| [cost-of-remembering](https://github.com/RinDig/cost-of-remembering) | 2026-08-05 | 6.7 MB | LongMemEval harness, run data, 129 agent-built memories, LaTeX paper |
| [agentless](https://github.com/RinDig/agentless) | 2026-10-21 | 26 KB | Thin `/agentless` skill: 2-4 questions to numbered stage folders |

Related paper: *Interpretable Context Methodology: Folder Structure as Agent Architecture*
([arXiv:2603.16021](https://arxiv.org/abs/2603.16021), Van Clief & McDermott).

## Verdict

**Adopt the method, not the harness.** ICM is a good fit for Grove's central constraint:
small local models with small context windows (1024 tokens for Grove's resident GGUF worker,
2048 for the native runtime) running on ARM single-board computers. Grove currently replays
only the last 6 turns (`memory.py:history`) plus two FTS5 "older" snippets
(`workspace.py:context`) into every model call. That is a fixed-size, opaque, database-only
window. ICM's contribution is a *layered, bounded, human-readable* context loader in which a
small catalog points to plain markdown leaves and a step loads only the leaves it needs.

The strongest part of the four repos is the **measurement** in `cost-of-remembering`, and
what it measures is **context economy**, not an accuracy win. Grove should adopt ICM for
context economy, inspectability and editability, and should **not** expect an accuracy gain
or a need for a cloud model.

## What each repository actually contains

### 1. Interpretable-Context-Methodology (specification)

Five-layer routing hierarchy, read down and stop as soon as the step has enough:

| Layer | File | Question | Role |
|---|---|---|---|
| L0 | `AGENTS.md` / `CLAUDE.md` | Where am I? | small routing catalog |
| L1 | root `CONTEXT.md` | Where do I go? | task routing |
| L2 | stage `CONTEXT.md` | What do I do? | **control point**: explicit Inputs table |
| L3 | `references/`, `_shared/` | What rules apply? | factory (stable across runs) |
| L4 | `output/`, run artifacts | What am I working with? | product (new every run) |

Fifteen patterns in `_core/CONVENTIONS.md`, notably: **stage contracts** (Inputs / Process /
Outputs, plus Check in `icm-architect`), **output folders as handoffs** (a person can edit the
file and the next stage picks up the edit), **checkpoints** between process steps, **stage
audits** with unambiguous pass conditions, **docs over outputs** (do not learn quality from
earlier, worse outputs), **shared constants**, **one-way cross-references**, and
`{{PLACEHOLDER}}` onboarding with section-scoped `{{?SECTION}}` conditionals
(`_core/placeholder-syntax.md`).

Guardrails: `CONTEXT.md` under 80 lines, references under 200 lines, plain English,
`.gitkeep` for persistent empty folders, no em dashes.

### 2. icm-architect (build & restructure tooling)

`SKILL.md` defines ten invariants, three primitives (**sequence**, **shelf**, **catalog**),
five forms (Pipeline, Record library, Knowledge bundle, Context map, System map), two modes
(Build, Restructure), and a **walk test**: an agent with no memory must be able to orient,
act, and report status from files alone.

The Restructure mode is unusually careful and worth copying verbatim in spirit:
inventory before touching, classify every file as catalog / contract / factory / product /
dead, **find what points at each file before proposing a move**, present a migration map for
approval, then copy / verify parity / remove, then walk-test. It also warns about
case-folded destination collisions on Windows and macOS (`CONTEXT.md` vs `context.md`).

Its four tools are standard-library Python 3: `links.py` (relative links and contract Inputs
resolution, optional JSONL graph), `index.py` (generated `_index.md` from frontmatter),
`quotes.py` (verbatim quote checking with position and negation checks), `viz.py` (589 lines
of Cytoscape HTML). `links.py` and `index.py` are small and clean; `quotes.py` is niche;
`viz.py` loads Cytoscape and marked from jsDelivr, which violates Grove's offline-first rule.

### 3. cost-of-remembering (empirical evidence)

Harness under `lme-icm/`: an agent files conversations one at a time into a markdown
directory (`lme/build.py`, `GUIDED_SYSTEM` with 7 invariants versus `AUTONOMOUS_SYSTEM` with
no conventions), and a second agent answers LongMemEval questions by walking the folders with
`list_dir`, `read_file`, `grep`, `answer` (`lme/walk.py`, `lme/tools.py`). No embeddings, no
vector database. `Workspace._resolve` confines every path to the archive root; `BuildWorkspace`
in `lme/tools_write.py` adds `write_file`, `edit_file` and a confined `bash` allowlist.

Numbers from the generated paper tables (`paper/tables/main.tex`, `significance.tex`,
`marginal.tex`, `portability.tex`), 39 shared questions, ~48 sessions per history,
Claude Sonnet 5 writer/reader, GPT-4o judge:

| System | Accuracy | Tokens/query | $/query | $/build |
|---|---|---|---|---|
| Long-context | 0.872 | 184,186 | 0.3720 | - |
| ICM (guided) | 0.744 | 5,314 | 0.0177 | 2.46 |
| Autonomous (no conventions) | 0.615 | 4,540 | 0.0154 | 1.69 |

- 97.1% fewer tokens per query, 95.2% lower query cost; break-even after ~7 queries.
- Long-context vs guided: 8 vs 3 discordant pairs, **p = 0.227** (not significant).
- Long-context vs autonomous: 13 vs 3, **p = 0.021** (significant).
- Guided vs autonomous: 6 vs 1, **p = 0.125** (not significant). The paper is explicit that
  this is an *asymmetry argument* for the conventions, not a direct demonstration.
- Marginal ingestion cost rises early then flattens (~$0.049 to ~$0.055 per session across
  buckets), so the gap widens as history grows.
- Cross-vendor portability (5 questions): GPT-5.5 reading a Sonnet-built memory scored 0.800
  at 6,098 tokens/query versus 0.800 at 115,476 for GPT-5.5 long-context.

**Limitations stated by the authors, confirmed by reading the results:** one user, one
writer, one reader, synthetic English chat history; accuracy ordering reversed twice between
n=5, n=20 and n=39; cost figures moved under 4%; build cost is dominated by an LLM agent
($2.46 per memory), which is not replicable with Grove's local models; no multi-user or
multi-month evidence. The harness's bash confinement (`_check_command` in `tools_write.py`)
only checks tokens split by `shlex`, not redirections, newlines, or `$(...)`, so it is weaker
than its docstring suggests.

### 4. agentless

A single `SKILL.md` plus 7 templates. It narrows ICM to the smallest useful shape:
2-4 questions, then `CLAUDE.md` (map + routing table), `AGENTS.md` (one-line pointer),
`CONTEXT.md` (stages on one screen), `input/`, `_shared/rules.md`, `_shared/done.md`, and
numbered `stages/NN_<job>/CONTEXT.md` plus a `NN_check/CONTEXT.md` check stage.

Three practices are genuinely good and transfer directly:
- **Fresh-context check**: the check stage must run in a context that did *not* produce the
  work, and it may not fix anything, only emit `SHIP` or `FIX`.
- **`(assumed)`** markers on every default the agent chose, removed once the owner confirms.
- **Walk it cold** after scaffolding: start at the entry file, open only named paths, and
  verify status can be read from `stages/*/output/` alone, under ~4,000 tokens for the
  entry + one contract + that stage's every-run files.

It also states plainly when a folder is the wrong tool: real-time multi-agent collaboration,
many users sharing one pipeline, or mid-run autonomous branching. Grove's cluster relay and
autonomy loop fall into those categories and should stay code.

## What does not transfer to Grove

1. **Auto-loaded `CLAUDE.md` / `AGENTS.md`.** Those conventions belong to Claude Code /
   Codex. Grove has no such runtime; the loading must be explicit Python with budgets, not
   a hope that a third-party agent notices a file.
2. **API-priced economics.** Sonnet 5 prices and GPT-4o judgments are not Grove's costs.
   What transfers is *token count*, which is the scarce resource on a 1024-token GGUF or
   native model. A 97% reduction in retrieved tokens is worth more on Grove than in the paper.
3. **Unchecked LLM-built memory.** Filing every conversation through a frontier model cost
   $2.46 per memory, so Grove still files deterministically on-device by default. A model
   may write notes too (that is `tools_write.py`, now `icm_write.py`), but only through the
   fact gate: quotes are matched against `sources/raw/`, path citations must resolve,
   keep-out phrases are refused, and `status: verified` survives only when every claim
   carries a quote that checks out (see the deep audit below).
   A claim the model cannot support becomes a stub with the reasons attached, which is the
   difference between a model checking itself and a script checking the model.
4. **`viz.py` CDN dependency.** jsDelivr at view time conflicts with offline-first.
5. **Shell-based agent writes.** `tools_write.py` also hands the agent `bash`. Grove keeps
   the file verbs and refuses the shell: the dashboard is a local HTTP service, and
   `code_workspace.py` / `workspace.py` already carry the confinement conventions. A note
   path is validated by `icm_core.safe_relative` and the gate, not by a shell.
6. **Trademark.** Several documents write `ICM™` / `Interpretable Context Methodology™`.
   The repositories are MIT-licensed for code and text, but Grove should attribute the
   method and cite the paper without adopting the trademark as Grove's own product name.

## Implementation in Grove

Implemented on this branch, all standard library at import time:

| Module | Maps to | What Grove gets |
|---|---|---|
| `icm_core.py` | `lme/tools.py`, `links.py`, `index.py`, `references/core.md` | Sandboxed markdown workspace verbs, layered context assembly with explicit char/token budget, generated `_index.md`, link/Inputs validation, disk-status reader, walk test |
| `icm_memory.py` | `lme/build.py`, `lme/walk.py`, `cost-of-remembering` conventions | Per-session file-backed chat memory under the data root: catalog, factory rules, shelves (`people/`, `topics/`, `events/`, `sessions/`), deterministic filing, layered retrieval with token accounting, optional tool-walk callback |
| `icm_forms.py` | `icm-architect` `references/forms.md`, `system-map.md`, `bundle-from-sources.md`, `assets/templates/*` | All five forms (pipeline, record library, knowledge bundle, context map, system map) with their shelves, stamps and structural checks, plus the standalone `_tools/index.py` |
| `icm_quotes.py` | `icm-architect` `scripts/quotes.py` | Quote integrity: verbatim matching, timed and paged sources, ordered cuts, negation guard, "In their words" citations, `_meta/keep-out.txt` enforcement |
| `icm_viz.py` | `icm-architect` `scripts/viz.py`, without the CDN | Self-contained `_map.html`: inline CSS and SVG link graph coloured by note type, plus stage, record and check summaries |
| `icm_write.py` | `cost-of-remembering` `lme/tools_write.py`, without the shell | Write-side tool schemas (`memory_write`, `memory_edit`, `memory_append`, `memory_verify`, `memory_done`) behind a mechanical fact gate: typed frontmatter, verbatim quotes, resolvable citations, keep-out enforcement, stub-first promotion and `verify()` demotion to `stale` |
| `icm_ingest.py` | `cost-of-remembering` `lme/ingest.py`, retargeted at SQLite | Copies notes, preferences, `/teach` answers, work items, turns, studied passages, uploaded books, installed packs and indexed documents out of Grove's stores into session memory, `records/`, `sources/raw/` + `concepts/`, or `input/`, with provenance frontmatter, content-compare idempotency and a plan-only mode |
| `icm_workspace.py` | `icm-architect` Build + Restructure + System map, `agentless`, `_core/templates` | Numbered stage workspaces with contracts, `_shared/rules.md` + `done.md`, check stage and `check.md` verdicts, run status/archive, fresh-context `brief`, `save_output`, read-only restructure migration plan and readable system map |
| `dashboard_icm.py` | walk test + edit surface + write/ingest | 20 local dashboard actions: memory inspection, editing, tidy, measure, note writing through the fact gate, verify, database import, workspace scaffold/brief/save/check/archive/audit/quotes/map, restructure plan and system map; preview mode read-only or disabled |
| `docs/ICM_MEMORY.md` | method docs | Grove-specific operator documentation and honest limits |

The method's full surface, and where each part lives in Grove:

| Upstream primitive | Grove implementation | Status |
|---|---|---|
| L0/L1 catalog and routing | `AGENTS.md`, `CONTEXT.md`, generated `_index.md` | adopted |
| Layered loading under an explicit budget | `icm_core.context_bundle` + `icm_memory.retrieve` (budget, `files_read`, `chars`, `est_tokens`, `saved_pct`) | adopted |
| Catalog routes drive the read | `_route_boosts` (preference → `topics/`, date → `events/`, name → `people/<name>.md`) plus a readable `trace` | adopted (extends upstream, which relies on an agent choosing) |
| One job per stage, plain-text interface | `icm_workspace.build` specialist/team contracts | adopted |
| Fresh context per stage | `brief` + `/icm brief`, `/icm run` (one stage, no transcript) | adopted |
| Fresh-context check, `pass` or `fail: why` | `icm_workspace.check` and `check.md` read by `status` | adopted |
| Factory vs product, archive closed runs | `_shared/`, `_archive/<date>/` | adopted |
| Walk test and link/Inputs validation | `icm_core.walk_test`, `links`, generated `_tools/check.py` | adopted |
| Restructure (7 steps) | read-only `plan_restructure`: inventory, classify, referrers, collisions, proposal | adopted as proposal only |
| System map form | `icm_workspace.system_map` plus the `system-map` scaffold form | adopted |
| Record library and context map forms | `icm_forms` scaffolds, stamps and structural checks | adopted |
| Knowledge bundle from sources | `icm_forms` bundle scaffold + `icm_quotes` quote integrity | adopted |
| `quotes.py` | `icm_quotes.check` (same rules, no `sys.exit`, no shell) | adopted |
| `viz.py` | `icm_viz` self-contained HTML/SVG map | adopted without the jsDelivr dependency |
| Context measurement (`measure_context.py`) | `/icm measure`, `icm_memory.measure` | adopted offline, chars/4 estimate, no API key |
| Tool walk with read budget | `icm_memory.walk` (`list_dir`/`read_file`/`grep`/`answer`) | available to callers; deterministic `retrieve` is Grove's default |
| Write tools (`tools_write.py`) | `icm_write.WRITE_TOOLS`, `Writer`, `walk(writes=True)` | adopted, gated; the `bash` verb is not |
| Building a memory step by step (`lme/ingest.py`, `lme/build.py`) | `icm_ingest.apply` from `assistant.db`, `packs.db`, `knowledge.db`; `/icm ingest` | adopted, retargeted at SQLite instead of LongMemEval sessions |
| Evidence lifecycle (stub → verified → stale) | `icm_write.verify`, `/icm verify`, `icmWrite`/`icmVerify` actions | adopted |
| `_core` conventions (`CONVENTIONS.md`, templates) | `setup/questionnaire.md`, `skills/`, `Checkpoints` + `Audit` sections, `_tools/status.py` pipeline diagram, `{{PLACEHOLDER}}` naming | adopted as formatting, not as a runtime |
| Example workspaces and skill assets | used as the shape imported cards and stage contracts copy | adopted as formatting reference |
| LongMemEval harness (`data.py`, `judge.py`, `metrics.py`, `baselines.py`, `llm.py`) | not ported | needs the dataset and paid API keys; Grove's claim is measurement, not scoring |
| Memory lifecycle / "most recent wins" | `/icm tidy`: duplicate collapse, digest archival by `keep_days`, index rebuild | adopted (Grove-specific) |
| Auto-loaded `CLAUDE.md`/`AGENTS.md` agents | not adopted: Grove's dashboard is the owner's surface | rejected |
| Shell write verb (`bash` in `tools_write.py`), CDN `viz.py`, `ICM™` naming | not adopted | rejected |
| Unchecked model writes into memory | replaced by `icm_write`'s fact gate | rejected as-is, adopted gated |

Design decisions for Grove:
- **Deterministic by default, no new model calls, no network, no embeddings.** Filing and
  retrieval are pure Python so a Pi Zero W gets the same behavior as a desktop.
- **Session isolation.** Each Grove workspace name gets its own memory directory; a slug
  hash keeps arbitrary session names safe on disk. `/clear` removes that memory too, and a
  `session_state` generation counter prevents stale writes.
- **Prevent, not compress.** Context is capped before it reaches the model; each request
  reports `files_read`, `chars` and estimated tokens so the saving is auditable.
- **Every output is an edit surface.** Leaves are plain UTF-8 markdown; the owner can edit
  them in the dashboard or with any editor and the next request uses the edited text.
- **Checks before moves.** Restructure mode only proposes; it never moves Grove's files.
- **Respect existing boundaries.** Stdlib only, no numpy import at startup, strict request
  validation, preview-mode restrictions, and no new unauthenticated HTTP routes.

## Deep audit (second pass)

The second pass read every ICM module end to end, then checked each suspected
defect against a fixture before changing code. `tests/test_icm_audit.py` pins
each defect. On the previous commit 29 of its 31 tests fail. The two that pass guard behaviour that
already held (`test_a_cut_quote_must_not_drop_a_negation`, `test_a_changed_row_still_updates_its_file`).
All 31 pass now.

| # | Area | Defect | Fix |
|---|---|---|---|
| 1 | fact gate | `verified` with no real evidence: a placeholder, a URL, a database row or another model note each counted as a citation | Only a quote checked against `sources/raw/` is evidence; every claim line of a verified note needs one |
| 2 | fact gate | `edit` and `append` wrote a failing note still marked `verified` | Both demote to `stub`, as `write` does |
| 3 | quotes | A plain-source quote matched inside other words: "oil was dry" verified against "soil was dry" | Matches must start and end on word boundaries |
| 4 | frontmatter | `status: verified # note` parsed as the literal value, so it could never verify | A ` #` starts a YAML comment, as in a real parser |
| 5 | memory tidy | `consolidate` deleted an old digest even when its archive copy failed | Archive first; on failure the digest stays and is reported |
| 6 | memory tidy | Dedupe rewrote `sources/raw/`, which is verbatim | Tidy touches only the memory's own leaf shelves |
| 7 | chat `/icm` | A name that slugs to nothing (`!!!`) pointed at the folder holding every workspace, and an import wrote there | Empty slugs are refused |
| 8 | import | Documents over about 60 KB were always skipped, and the bundle card pointed at a raw copy that was never written | Raw copies are cut to fit, with the cut marked |
| 9 | import | An edited row appended beside its old line, so a memory leaf held both values | Memory rows are keyed by citation; a changed row replaces its line |
| 10 | import | Two rows with the same file name overwrote each other on every run | Colliding names get a stable suffix; a re-run is unchanged |
| 11 | import | `sources=[]` imported everything | An empty list imports nothing; the dashboard refuses it |
| 12 | import | A pack name with `_` was quoted against a raw file named differently | The raw file's stem is the citation key |
| 13 | import | `index: false` fell back to a `knowledge.db` in the working directory | Matches Grove: off means off |
| 14 | core files | Writing onto a directory raised an uncaught error | Returned as a rejection |
| 15 | core files | `grep` and listing followed symlinks out of the workspace | Symlinks are skipped |
| 16 | workspace | `archive` crashed when the workspace had no `stages/` folder | Archives the input alone |
| 17 | gate | `MAX_WRITES` was defined but never enforced | A run is capped at 200 write calls |
| 18 | import | Imported files and citations embedded the absolute path of the database, leaking the home directory into shareable workspaces | Files cite the database's name only |
| 19 | import | A source with more rows than the limit was cut with nothing said (notes, packs, documents) | Each source reads `limit + 1` rows to detect a cut; the plan, report and summary name the cut sources |
| 20 | import | Packs were read in alphabetical order under one global cap, so only the first few packs were ever imported; the pack list itself stopped at 40 | Every pack gets a fair sample (12 facts each, window query); up to 60 packs |
| 21 | import | Re-importing unchanged rows rewrote every file, because the import date changed | A re-import renders the file with its own first-import date; only a real change in the data writes |
| 22 | import | A quote cut mid-word (`Due to var`) could never be checked, so imported quotes failed the gate | Cuts fall between words and end with `...`, the form the checker accepts |
| 23 | import | Imported concept cards were `verified` but held prose with no quote, so every card was demoted by the first `/icm verify` | Imported cards are `active` (a copy), not `verified`; source cards are `verbatim` |
| 24 | gate | `verify` read only the first 400 notes and reported ok; the map stopped at 400 too | The walk reads up to 5,000 notes and reports a workspace past that as not ok |
| 25 | gate | `verify` treated verbatim raw copies as notes and rejected their status | Raw copies are not notes; `verbatim` is a valid status on source cards |
| 26 | gate | A source over 4 MB was read as empty, so every quote from it said "not found" | Reported as a source that cannot be checked |

Seeding added two sources from the session database that the ingest did not
read: studied passages (`readings`) and uploaded books (`book_text`).

### Seeding record

Grove's databases are per-user. The sandbox holds no user's `assistant.db` or
`knowledge.db`, so the one Grove database with content to seed from here is the
offline pack store. The 50 bundled packs were installed into a scratch
`packs.db` with `packs08.install_all` (439,600 facts, the same installer the app
uses). The ingest then wrote the `Grove packs` bundle, in the dashboard's own
workspace folder:

| Check | Result |
|---|---|
| Files written | 586 (2.5 MB), under the 600-file cap; 50 raw copies, 536 concept cards |
| Re-import of the same rows | 0 new, 0 updated, 586 unchanged |
| `/icm quotes` | 544 quotes checked, 0 problems |
| `/icm verify` | 536 notes read (the whole bundle), 0 problems, 0 stale |
| Absolute paths in the bundle | none |

The pack bundle samples 12 facts per pack; a cut is reported on each import.
Personal memory (notes, preferences, turns, studied passages, books) needs the
user's own session database, so it is seeded from the dashboard's *Import from
the databases* on their machine, not from this sandbox.

## Verification record

Checked on this branch (Python 3.11, `OPENBLAS_NUM_THREADS=1`):

| Check | Result |
|---|---|
| `python -m unittest discover -s tests -p 'test_icm_*.py'` | 126 ICM unit/integration tests, OK |
| `python run_tests.py` | 1949 tests: all pass except one intermittent error in `test_lamq88` (temp-folder cleanup race in a worker test this branch does not touch; passes on re-run). 4 skipped: platform/optional |
| `python reasoning_eval.py`, `python growth_benchmark.py --no-save` | both exit 0 |
| Live dashboard smoke (real `dashboard.Handler`, no mocks) | all 20 ICM actions return HTTP 200, including all five forms, quote checks, the offline map, measurement, a fact-gated note, verify and a database import into memory, a library and a bundle; missing fields, unknown forms and sources, bad flag types, unsupported import targets and `../` escapes are rejected with 400 |
| `node --check web/icm.js web/shared.js web/editor_loader.js` | clean |
| `tests/payload_golden.txt` | regenerated for the nine new payload files (552 entries) |

Browser `playwright` specs (`npm run test:browser`) were not run here because the
sandbox cannot download Chromium; the CI `browser` job covers them. The three
ICM behaviours they exercise are covered in `tests/test_icm_integration.py`
through the same actions the browser calls.

## References

- Van Clief & McDermott, *Interpretable Context Methodology: Folder Structure as Agent
  Architecture*, [arXiv:2603.16021](https://arxiv.org/abs/2603.16021).
- Van Clief, McDermott & Kumar, *The Cost of Remembering: Filesystem Memory Against Long
  Context on LongMemEval*, 2026 (`cost-of-remembering/paper/main.tex`).
- Wu et al., *LongMemEval*, ICLR 2025, [arXiv:2410.10813](https://arxiv.org/abs/2410.10813).
