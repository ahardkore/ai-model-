# Context memory: plain folders instead of a long chat window

Grove 1.9.0 adds a file-backed conversation memory built on the Interpretable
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

## Dashboard panel

**Create & organize → Context memory** opens the panel:

- status, walk-test verdict, file count and leaf list for the current workspace;
- file viewer and an edit box for markdown leaves (the "every output is an
  edit surface" property: your edit is used on the next request);
- **Folder workspaces**: scaffold a numbered ICM stage workflow (specialist or
  team shape) with contracts, `_shared/rules.md`, `_shared/done.md`, a
  fresh-context check stage and a standalone `_tools/check.py`; record `pass`
  or `fail` verdicts, inspect disk status and walk test, and archive a run;
- **Restructure plan**: read-only inventory of a folder inside Grove that
  classifies files as catalog / contract / factory / product / review, finds
  referrers and flags case-folded collisions. It never moves or deletes files.

Mutating actions are disabled in shared `--preview` mode.

## Settings

`settings.json`:

```json
"icm": {"enabled": true, "budget_chars": 1200}
```

`enabled: false` stops both retrieval and filing. `budget_chars` accepts 300 to
16000. Both are editable in **Conversation settings → JSON config files** and
take effect without restarting the dashboard.

## Honest limits

- Signal extraction is deterministic and shallow: it captures explicit names,
  preferences, ownership, people and dates, not subtle implication. It is a
  filing aid, not a fact extractor, and it can misread a sentence such as
  "I do not like X". Edit the leaf to correct it.
- The catalog costs a fixed ~150 tokens per query on small budgets. The budget
  cap prevents context blow-up rather than compressing history losslessly.
- Workspaces are isolated by Grove workspace name. There is no cross-workspace
  memory sharing and no multi-user writer protocol; the upstream research did
  not evaluate either.
- Plain files are not encrypted and are included in Grove's data-folder backup.
  The dashboard has no login in normal mode, so keep it on loopback or a
  trusted network.
