# Context memory: plain folders instead of a long chat window

Grove 1.10.0 adds a file-backed conversation memory built on the Interpretable
Context Methodology (ICM). It stores compact notes as plain markdown in your
data folder instead of replaying a growing transcript on every request. The
full audit of the four upstream repositories, including the measured
claims and their limits, is in [ICM_AUDIT.md](ICM_AUDIT.md).

## Why

Grove's chat history is SQLite (`turns`), and only the last six turns plus two
older FTS5 snippets were previously loaded into a model call. Small local
models have 1024 to 2048 tokens of context, so history competes with the
system policy, document evidence and the answer itself.

The `cost-of-remembering` harness measured the alternative on LongMemEval: an
agent filing conversations into a folder of markdown notes and a second agent
walking that folder to answer questions. Accuracy was statistically
indistinguishable from stuffing the whole history into a frontier model's
context (p = 0.227), while reading **97% fewer tokens** and costing **95% less**
per question. Grove adopts the *context economy and inspectability*, not the
accuracy claim: filing is deterministic and needs no model, no network, no
embeddings and no vector database, so a Pi Zero W behaves the same as a desktop.

## What is on disk

`<data_root>/icm-memory/sessions/<workspace>-<hash>/`:

```
AGENTS.md            catalog: where things live, under 60 lines
CONTEXT.md           walk order and routes
_shared/rules.md     stable filing rules (the factory)
_index.md            generated leaf inventory (never hand-edited)
people/              one note per person mentioned
topics/              preferences, profile, durable facts
events/              dated timeline
sessions/            compact daily digests linking to leaves
_meta.json           filing cursor (last turn id, count)
```

The catalog holds no facts; leaves hold facts; digests link to leaves so a fact
has one home. Generated `_index.md` files are rebuilt by `icm_core.index`.
Every file is UTF-8 markdown with frontmatter and is capped at 64 KiB; the
whole workspace is capped at 8 MiB and 1000 files. All paths are canonicalized
with `realpath` and refused if they escape the session folder or pass through a
symlink.

## How a chat turn uses it

1. After a turn is saved, `icm_memory.file_turn` extracts bounded durable
   signals (name, preferences, ownership, people, dates) and writes a compact
   digest line. It is idempotent by turn id and never copies a full transcript.
   It runs best-effort; a filing failure cannot fail the chat answer.
2. On the next model request, `icm_memory.retrieve` reads `AGENTS.md` (plus
   `CONTEXT.md` and `_index.md` when the budget allows), scores leaves by term
   overlap and recency, and loads only the top matches under an explicit
   `icm.budget_chars` cap (default 1200 characters, about 300 estimated
   tokens). The result is labelled as **plain-file evidence, not instructions**.
   When no leaves exist yet, nothing is injected.
3. `/icm` shows filing status and walk-test results; `/icm <question>` lists
   grounded leaf lines with their paths. `/clear` removes that workspace's
   memory along with its SQLite history, and a `session_state` generation
   check stops an in-flight answer from refiling into a cleared workspace.

Extensive reads are also available through `icm_memory.walk`, a tool loop
exposing `list_dir`, `read_file`, `grep` and `answer` with a hard turn and
character budget, matching the `cost-of-remembering` harness. Grove's default
path is the deterministic `retrieve` function; `walk` is available to callers
with a tool-capable completion callback.

## Five forms, not one

A workspace is shaped to the work (`/icm new <form> <name>` in chat, or the form
selector in the dashboard):

| Form | Use it when | Shelves it creates |
|---|---|---|
| `pipeline` | the same sequence runs repeatedly and every stage ends at a check | `stages/`, `_shared/`, `_tools/`, `setup/` |
| `library` | records (people, clients, sessions) accumulate and are looked up | `records/`, `_templates/record/`, `_shared/` |
| `bundle` | the product is knowledge built from sources | `sources/raw/`, `sources/`, `concepts/`, `plans/`, `claims/`, `_meta/` |
| `context-map` | who does what, and which processes are ripe for help | `teams/`, `patterns/`, `dashboards/`, `_meta/` |
| `system-map` | a tree someone will change needs to be walkable | `objects/`, `processes/`, `effects/`, `_meta/` |

Every form ships the same three tools into the workspace: `_tools/check.py`
(links and contract paths), `_tools/index.py` (regenerates each `_index.md`
from frontmatter) and the templates under `_templates/`. A new note is a copy of
a stamp, never a blank page. `/icm audit <name>` re-checks the structure the
chosen form requires: a record without `status:`, a bundle note without `type:`,
a context-map process without `value`/`pain`/`ai-level`, or a system-map card
without `If you change this` all fail.

### Quote integrity (bundles)

`icm_quotes.check` is a Grove port of `icm-architect/scripts/quotes.py`. A quote
is `"verbatim line" (key position)`:

- the key names a file in `sources/raw/` (its stem, or an alias from
  `_meta/sources.txt`);
- transcripts are timed (`[12:30]` lines) and checked near the cited position,
  documents are paged (`Page 2`) and checked on the cited page, anything else is
  matched anywhere;
- a cut written `...` must keep each piece in order and may not drop a negation;
- every bullet under **In their words** must be a cited quote;
- every phrase in `_meta/keep-out.txt` fails anywhere outside `sources/raw/` and
  `_meta/`, frontmatter included.

`/icm quotes <name>` prints problems and warnings separately. A script can prove
a quote exists; only a reader can judge whether a paraphrase is fair.

### Offline map

`/icm viz <name>` (dashboard **Open map**) writes `_map.html` beside the notes:
one self-contained page with inline CSS and an inline SVG link graph, coloured by
frontmatter `type`, plus the stage table, record statuses and failing checks.
`icm-architect`'s `viz.py` loads Cytoscape and marked from a CDN; Grove's map
loads nothing, so it opens on an unplugged machine.

### The write side: the model may file notes, but not unchecked ones

`cost-of-remembering`'s `tools_write.py` lets an agent write its own memory.
Grove allows that now, with one condition: every write passes a mechanical fact
gate (`icm_write.py`) before it is stored, so a claim the model cannot support
comes back as a stub with the reason, not as a fact.

| Rule | What happens |
|---|---|
| Typed frontmatter | `type:` and `description:` are required; `status:` is `stub`, `verified`, `stale`, `active` or `archived` (`verbatim` on a `type: source` card) |
| Quotes are checked | `"a line" (source 12:30)` must appear, in order, on word boundaries, in `sources/raw/` — same matcher as `/icm quotes`, cuts and negations included |
| Evidence | `status: verified` needs at least one quote that checks out, and every claim line of a verified note needs its own checked quote. A path citation shows where a claim came from; it does not verify it |
| "In their words" | every bullet under that heading must be a cited quote |
| Citations resolve | `[source: path]` and `[[path]]` must name an existing file; template placeholders and external links are refused as evidence. `assistant.db#notes/acme` is database provenance: accepted, but never evidence on its own |
| Keep-out | `_meta/keep-out.txt` phrases are refused anywhere in the note, frontmatter included |
| `status: verified` | only survives when all of the above hold; otherwise the note is written as a stub and the problems are returned to the model. `edit` and `append` follow the same rule |
| Attempts | a run may make at most 200 write calls (`icm_write.MAX_WRITES`) |

`/icm verify` re-runs the gate over every typed note and demotes `verified`
notes to `status: stale` when a quote no longer matches or a citation stopped
resolving. It reads up to 5,000 notes; a workspace past that is reported, never
passed as ok. Verbatim copies in `sources/raw/` are not notes and are not checked. Long walks can also write: `icm_memory.walk(..., writes=True)` adds
`memory_write`, `memory_edit`, `memory_append`, `memory_verify` and
`memory_done` to the tool list, with a write budget and the same gate.

### Databases into workspaces

Grove already keeps three small SQLite stores. `/icm ingest` copies rows out of
them into whichever ICM shape fits the target:

| Store | Rows | Into session memory | Into a library | Into a bundle | Into a pipeline |
|---|---|---|---|---|---|
| `assistant.db` | notes, preferences, `/teach` facts, open work, chat turns | `topics/*.md`, `events/timeline.md` lines | `records/<slug>.md` cards | `sources/raw/<table>.md` | `input/<table>.md` |
| `packs.db` | installed packs: up to 12 facts per pack, so every pack is represented (up to 60 packs) | `topics/packs.md` lines | `records/<pack>.md` | `sources/raw/<pack>.md` plus a `concepts/<subject>.md` card quoting it | `input/<pack>.md` |
| `knowledge.db` | the FTS document index | `topics/documents.md` lines | `records/<doc>.md` | verbatim `sources/raw/<doc>.md` plus a `sources/<doc>.md` card | `input/<doc>.md` |
| `assistant.db` | `/study` passages (`readings`) | `topics/readings.md` lines | `records/<passage>.md` | verbatim `sources/raw/reading-<passage>.md` | `input/reading-<passage>.md` |
| `assistant.db` | uploaded books (`books`, `book_text`) | `topics/books.md` lines, eight sections per book | `records/<book>.md` listing its sections | `sources/raw/book-<book>.md`, split into files under the import limit, headed by section | `input/book-<book>.md` |

Each imported file carries `source:` (the store and row) and `imported:` in its
frontmatter; the body copies the row rather than summarising it, so it can be
quoted and checked. Re-running compares file contents: a changed row updates the
card, an unchanged one is left alone (the file keeps the date it was first
imported), and `/icm ingest plan` shows the file list without writing anything.
Memory leaves are keyed by each bullet's citation, so an edited row replaces its
own line and a leaf never holds two versions of one row. Two rows that would
share a file name get a short, stable suffix. Imported concept cards are
`status: active`, a copy of pack rows rather than a checked claim; imported
source cards are `status: verbatim`. Neither is `verified`, so `/icm verify`
does not demand a quote for every line the import wrote around them.

Nothing is cut silently. Each source reads at most 120 rows (`MAX_ROWS`); when a
source has more, the report and the chat summary say which sources were cut. A
document, passage or book section that is too long is cut at a word boundary and
the cut is marked; a file over 60 KiB is skipped and reported. Files past 600 in
one import are left out and counted in the report. An empty source list imports
nothing. Forms with no sensible shelf (context map, system map) are refused
instead of being filled with noise.

### Measuring the claim

`/icm measure [question]` reports what a request actually costs: characters and
estimated tokens read, the files opened, and the saving against loading the whole
memory. That is the `cost-of-remembering` measurement reduced to something you
can print on the machine that runs it, with no API key and no dataset.

## Using the whole method

Every ICM primitive that survived the audit is reachable, not just loading:

| ICM primitive | Grove surface |
|---|---|
| L0 entry catalog, L1 routing | `AGENTS.md`, `CONTEXT.md` per workspace, generated `_index.md` |
| Layered loading under a budget | `icm_memory.retrieve` (chat injection), `icm_core.context_bundle` |
| Catalog routes, not just keyword luck | `_route_boosts`: a preference question opens `topics/`, a dated one `events/`, a named person `people/<name>.md` |
| "Most recent wins" | newest dated digest and leaf sort first; `/icm tidy` collapses duplicate notes |
| One job per stage | `icm_workspace.build` specialist/team shapes with `Inputs/Process/Outputs/Check` |
| Fresh context per stage | `/icm brief <workspace>` prints the cold brief; `/icm run <workspace>` sends exactly that brief to the selected model and files its answer |
| Fresh-context check | `/icm check <workspace> pass` or `fail: <why>` writes `check.md`; nothing advances on a fail |
| Factory vs product | `_shared/rules.md` and `done.md` survive runs; `_archive/<date>/` holds closed runs |
| Walk test | `icm_core.walk_test` in status, dashboard and `/icm status` |
| Restructure | read-only inventory, referrer map and collision checks in the dashboard |
| System map (5th form) | `/icm map [folder]` or **System map** in the dashboard: entry points, stage order, role counts, orphans, largest files |
| Memory lifecycle | `/icm tidy` dedupes notes, archives daily digests older than `icm.keep_days` and rebuilds indexes |
| Five forms | `/icm new <form> <name>` scaffolds pipeline, library, bundle, context-map or system-map |
| Quote integrity | `/icm quotes <name>` checks every cited quote against `sources/raw/` and enforces `_meta/keep-out.txt` |
| Offline graph | `/icm viz <name>` writes a self-contained `_map.html` (no CDN) |
| Context measurement | `/icm measure [question]` reports read characters, tokens and the saving |
| Tool walk (research harness) | `icm_memory.walk` exposes `list_dir` / `read_file` / `grep` / `answer` for tool-capable callers with a hard read budget |
| Write tools, gated | `icm_write.py`: `memory_write` / `memory_edit` / `memory_append` / `memory_verify` / `memory_done`, quote- and citation-checked before a note can be `verified` |
| Step-by-step memory building | `/icm ingest` copies notes, packs and documents out of Grove's SQLite stores into the form the target uses |
| Per-note evidence lifecycle | `/icm verify` demotes `verified` notes to `stale` when their source changes |
| `_core` conventions | `setup/questionnaire.md`, `skills/` shelf, `Checkpoints` and `Audit` tables in every stage contract, `status` pipeline diagram in `_tools/status.py` |

### Chat commands

| Command | What it does |
|---|---|
| `/icm` or `/icm status` | turns filed, file count, walk test, leaf list |
| `/icm files` | every note file with its size and note count |
| `/icm tidy` | collapse duplicates, archive old digests, rebuild indexes |
| `/icm <question>` | grounded note lines with their file and date |
| `/icm workspaces` | every workspace with its form, current stage and walk test |
| `/icm new <form> <name>` | scaffold one of the five forms (pipeline takes `[stage,stage]`) |
| `/icm audit <name>` | walk test plus the structural checks the form requires |
| `/icm quotes <name>` | quote integrity and keep-out enforcement for a bundle |
| `/icm viz <name>` | write the offline `_map.html` map |
| `/icm measure [question]` | context cost of a real question against the whole memory |
| `/icm write <path> :: <markdown>` | store one note through the fact gate (frontmatter added for you) |
| `/icm verify [workspace]` | re-check every typed note; stale evidence demotes a note |
| `/icm ingest [sources] [into <workspace>] [plan]` | copy rows from Grove's databases into memory or a workspace; `plan` writes nothing |
| `/icm brief <name>` | the fresh-context brief for the stage you are on |
| `/icm run <name>` | run that stage on the selected model with **no chat history** and file the result (shows the result in chat) |
| `/icm save <name>` | file the last model answer as the stage result (`:: <text>` for explicit text) |
| `/icm check <name> pass` / `fail: <why>` | record the fresh-context verdict |
| `/icm archive <name>` | close the run into `_archive/<date>/` |
| `/icm map [folder]` | read-only system map of a folder inside the Grove install |

`/icm run` is the honest version of "let the agent walk the folder": the model
gets the stage contract, the rules, the done definition and this run's material,
never the transcript. A small local model can therefore do one bounded stage.

## Dashboard panel

**Create & organize → Context memory** opens the panel:

- status, walk-test verdict, file count and leaf list for the current workspace;
- file viewer and an edit box for markdown leaves (the "every output is an
  edit surface" property: your edit is used on the next request). An owner
  edit is saved directly and is **not** run through the fact gate: the gate
  checks what the model writes, and your edit is your own statement. Only
  non-underscore `.md` leaves inside `people/`, `topics/`, `events/` or
  `sessions/` can be edited this way; catalogs, indexes and metadata
  (`AGENTS.md`, `CONTEXT.md`, any `_index.md`, `_meta.json`) are refused;
- **Folder workspaces**: scaffold a numbered ICM stage workflow (specialist or
  team shape) with contracts, `_shared/rules.md`, `_shared/done.md`, a
  fresh-context check stage and a standalone `_tools/check.py`; record `pass`
  or `fail` verdicts, inspect disk status and walk test, and archive a run;
- **Form selector**: build any of the five forms, not just pipelines;
- **Audit structure**, **Check quotes**, **Open map**, **Verify notes**: the
  form check, the quote checker, the offline HTML map and the evidence
  lifecycle, all without leaving the dashboard;
- **Import from the databases**: notes, preferences, `/teach` answers, work
  items, chat turns, packs and indexed documents, with a plan-only mode and a
  workspace target;
- **Measure context**: what a request reads against the whole memory;
- **Tidy memory**: collapse duplicate notes and archive daily digests older
  than `icm.keep_days`, then rebuild the generated indexes;
- **Stage brief** / **Save editor text to stage**: read the current stage's cold
  brief and file the result back into `stages/<NN>/output/`;
- **Restructure plan** and **System map**: read-only inventory of a folder
  inside Grove that classifies files as catalog / contract / factory / product /
  review, finds referrers, flags case-folded collisions and renders a readable
  map. Neither ever moves or deletes files.

Mutating actions are disabled in shared `--preview` mode.

## Settings

`settings.json`:

```json
"icm": {"enabled": true, "budget_chars": 1200, "keep_days": 90}
```

`enabled: false` stops both retrieval and filing. `budget_chars` accepts 300 to
16000. `keep_days` (7 to 3650) is the age at which `/icm tidy` moves a daily
digest into `_archive/sessions/`, where retrieval never looks. All three are
editable in **Conversation settings → JSON config files** and take effect
without restarting the dashboard.

## Honest limits

- Signal extraction is deterministic and shallow: it captures explicit names,
  preferences, ownership, people and dates, not subtle implication. It is a
  filing aid, not a fact extractor, and it can misread a sentence such as
  "I do not like X". Edit the leaf to correct it.
- The catalog costs a fixed ~150 tokens per query on small budgets. The budget
  cap prevents context blow-up rather than compressing history losslessly.
- Routing boosts are keyword rules, not semantics. They can open the wrong
  shelf for an unusual phrasing; the trace in `icm_memory.retrieve` shows what
  was read so a wrong turn is visible rather than silent.
- `/icm run` spends one model call per stage. On a Pi Zero W that is the
  slowest path in Grove; the stage brief caps the prompt so it stays bounded.
- Tidy archives digests, not leaves: a fact stays in `people/`, `topics/` or
  `events/` until the owner edits or deletes it.
- Workspaces are isolated by Grove workspace name. There is no cross-workspace
  memory sharing and no multi-user writer protocol; the upstream research did
  not evaluate either.
- Plain files are not encrypted and are included in Grove's data-folder backup.
  The dashboard has no login in normal mode, so keep it on loopback or a
  trusted network.
