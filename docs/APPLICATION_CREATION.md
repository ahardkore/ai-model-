# Application creation and optional REA tools

## Workflow

Open **Create application** next to the existing live-project coding tool. This
builder does not require `GROVE_PROJECT_ROOT`: it owns a separate application
catalog under `grove-data/applications/<session hash>/`.

1. Choose Python CLI, Python utility/library, or local web application.
2. Describe behavior, inputs/outputs and acceptance criteria. Optionally supply
   a file plan; otherwise Grove supplies a runnable standard-library starter.
3. **Create starter project** writes a scaffold, tests and instructions. A
   scaffold is a starting point, **not fulfillment of the description**.
4. **Generate implementation** uses the selected configured coding model. Files
   are generated in pairs with the other project files supplied as context.
   Python/JSON syntax and portable paths are checked before publishing a revision.
5. Edit files in the builder; saving creates another revision. Stale saves fail
   without overwriting another writer's changes. Unsaved edits remain in the
   editor when a save or generation fails.
6. **Test in configured container** uses the existing `GROVE_CODE_TEST_IMAGE`
   runner. **Test and repair** stops on success, or after two model repair
   attempts and a final test. There is no local execution fallback.
7. Resume a saved project later or **Export project ZIP**. The ZIP includes
   `GROVE-PROJECT.json`, syntax checks, latest test evidence and launch instructions
   supplied in the project's README. Read them before running the application.

No new approval dialogs were added. Existing isolation and manual deployment
remain: generated output is never automatically executed on the host, installed
as a service, copied into a live project, or deployed. Test results are evidence,
not assurance that an application meets its requirements. A model can write weak
tests or produce an incomplete implementation; independent checking is needed.

## Persistence and constraints

- Per-session catalogs; at most 100 projects, 50 revisions per project, 16 files,
  128 KiB per file, 512 KiB total generated source. Retention is manual.
- The current model drafting context is 16 KiB across files. Larger applications
  can be exported for external editing; this is not yet an unbounded repository
  agent. Description plus repair instruction must fit the existing 8,000-character
  request limit. GGUF completions request up to 4,096 tokens per file pair;
  provider-specific completion limits still apply.
- Each complete generation is published in a fresh revision. Earlier revisions
  and local edits within them are not overwritten. A failed generation leaves
  the previous revision selected. Process locks exclude overlapping mutations.
- Storage must be trusted against other local users changing paths during an
  operation. Application subtrees reject symlinks; the owner-selected data root
  may itself resolve through a deliberate installation symlink.
- Dependencies are described in generated manifests; they are not automatically
  installed. Starters use Python's standard library. Generated dependencies
  must exist in the trusted test image for isolated tests to use them.
- Creation/editing/export work without POSIX workspace file APIs. Isolated
  container testing currently requires the supported Linux host/runner; Windows
  does not gain support for POSIX-only workers through this feature.
- Browser generation is synchronous. If a request times out, reopen the saved
  project to check whether its revision completed. Closing the dialog is not
  cancellation. Browser reload does not recover an unfinished unsaved textarea.
- Local-web starters include a loopback-only launch command. Automatic preview
  lifecycle/proxying and desktop/mobile application scaffolds are not implemented.

## CLI

From the Grove source or installer application directory:

```sh
python application_cli.py --session owner create cli "Convert a CSV file into a summary report"
python application_cli.py --session owner list
python application_cli.py --session owner scaffold APPLICATION_ID
python application_cli.py --session owner generate APPLICATION_ID --model "Your configured coding model"
python application_cli.py --session owner open APPLICATION_ID
python application_cli.py --session owner test APPLICATION_ID
python application_cli.py --session owner repair APPLICATION_ID --model "Your configured coding model"
python application_cli.py --session owner export APPLICATION_ID --output my-application.zip
```

`--state` selects the Grove data directory (default `grove-data`). `--settings`
on generation/repair selects the model configuration. Export refuses an existing
output file rather than replacing it. A model must already be installed and
configured; a starter does not require a model.

## Optional REA integration

Upstream: <https://github.com/morluto/rea>, MIT licensed. Grove does not vendor
REA source or bundle its dependencies. The adapter targets **rea-agents 7.1.0**.
It exposes two tiers: bounded static operations — JavaScript inspection,
generic directory analysis, evidence-view projection, and provider/status
reports — plus a gated tier covering every remaining CLI command registered by
the pinned 7.1.0 (runtime captures, device operations, live instrumentation,
setup/update and more), available only after the owner records the legal
acknowledgment in the dashboard's Conversation settings. Native reverse
engineering is reported only through providers the owner configured and REA
doctor verified. The same
operations are wired into the coding skills and the dashboard `codeRea` action;
see [REA in Grove's coding skill set](AUTONOMY.md#rea-in-groves-coding-skill-set).

Install the pinned package in an owner-chosen tools directory, for example:

```sh
npm install --prefix /absolute/path/to/grove-tools --ignore-scripts rea-agents@7.1.0
export GROVE_REA_CLI=/absolute/path/to/grove-tools/node_modules/rea-agents/scripts/rea.mjs
```

Restart Grove with that environment. REA's declared Node.js requirement is
`^22.23.4 || ^24.22.1 || >=26.12.1`; the dashboard's browser-test Node version alone
does not establish compatibility. On Windows set `GROVE_REA_CLI` to the full `.mjs`
launcher path with compatible `node` on PATH, not an npm `.cmd` shim.

Select a `.js`, `.mjs` or `.cjs` file and click **Inspect JavaScript with REA**, or:

```sh
python application_cli.py --session owner inspect APPLICATION_ID app.js
```

REA's `analyze-javascript-application` accepts a directory, **not a standalone
JavaScript file**. Grove copies the selected text into a temporary application
folder with a minimal package manifest, checks `--version`, then invokes the
fixed command with `--json`. This analyzes only the selected file in that wrapper,
not its original dependencies or the whole application. Evidence is saved against
the current revision and displayed as text; it is not automatically treated as
model instructions or proof of correctness.

The adapter never installs tools. Static operations are fixed argv; gated
operations are limited to commands registered by the pinned version and require
the owner's recorded legal acknowledgment; the MCP server (`rea mcp`) is
reachable through Grove's session layer under that same acknowledgment,
unlocked once at dashboard startup. It bounds input,
output and elapsed time. REA still runs as an external local tool, **not an OS
sandbox**. Unix process-group cleanup terminates descendants; on Windows only the
started process is directly terminated. Output polling is not a filesystem quota.
Use the configured Docker runner, not REA, to execute generated application tests.

## Verification

- Python regressions cover starter execution (repository-authored templates
  only), session separation, revision persistence/export, generation failure,
  stale file saves, overlapping operations, path/syntax/size validation, symlinks,
  test evidence, bounded repair, API validation and the fixed REA command shape.
- Browser tests cover creation, edits, new revisions, text-only rendering,
  export without deployment and failed generation preserving the current source.
- REA 7.1.0 was installed in ignored scratch storage with install scripts disabled
  and exercised using Node.js 22.23.4 against a tiny authored JavaScript function.
  Actual JSON evidence was returned through the adapter. No machine-wide install
  or REA setup was run. Other REA operations/platforms were not functionally tested.
- Real coding-model application generation and Docker workload execution remain
  unverified in this environment. Synthetic model/runner tests cannot establish
  generated application quality or live-hardware reliability.

Final local results for this implementation: **548 Python tests successful
(3 skipped)** and **74 browser tests passed**. A source payload built with the
updated release builder also passed extracted-package startup, assets,
settings/activity, geography and cross-process lock checks on Linux x86-64.
JavaScript syntax checks and `git diff --check` passed. The scratch payload is not
a newly published installer release. CLI generation requires its configured model
runtime to be available; it does not perform model downloads or runtime setup.


## Evolving an existing application

The builder can add files (including initialized JSON files), remove the selected
file, and restore a retained file set. Every mutation creates a new revision;
removal does not delete earlier revision folders. Restoring also creates a new
revision, records its source and parent, and clears the latest test/REA evidence:
old passing results do not establish correctness of the new revision. Existing
revision-count and project-size limits still apply. File operations have no new
approval prompts.

The application API's `appSave` accepts a mapping of paths to complete text;
`null` removes a path. A batch can add/remove files together, enabling renames or
multi-file refactoring without publishing an intermediate file set. All changes
are validated together and require the expected current revision. At least one
file must remain. The browser exposes single-file additions/removals; use the CLI
or API for batch edits. Invalid changes and stale restores leave the selected
revision unchanged.

```sh
python application_cli.py --session owner history APPLICATION_ID
python application_cli.py --session owner edit APPLICATION_ID --current-revision CURRENT_ID --changes edits.json
python application_cli.py --session owner restore APPLICATION_ID EARLIER_ID --current-revision CURRENT_ID
```

Example `edits.json` (rename while adding a helper):

```json
{"old.py": null, "src/main.py": "answer = 42\n", "src/helpers.py": "value = 1\n"}
```

Revision provenance is stored separately from mutable latest-test evidence.
The current revision from an older project is recorded when it next changes.
Earlier legacy folders without retained file-list provenance are not guessed or
silently offered for restoration. These records are not tamper-proof: trusted
local owners can still edit stored files directly. Restore copies the retained
files as they exist when read, validates them, and requires fresh testing.

Opening a project now inventories `requirements*.txt`, standard `[project]`
dependencies/extras in `pyproject.toml`, and dependency groups in `package.json`.
This is declaration inspection only: package versions, licenses and compatibility
are not verified; URLs/includes/options are displayed but not followed; build
hooks are not run. Inventory output is bounded to 128 declarations. Unsupported
or malformed manifests are reported, not treated as an empty verified dependency
set. Custom dependency formats and transitive resolution are not implemented.

Follow-up results: **553 Python tests successful (3 skipped)**, **75 browser tests
passed**. New regressions cover batch add/rename/remove, retained file sets,
restore provenance, stale restore rejection, legacy-current migration, dependency
inspection, and readability after a 64 KiB test log. No commit, push, installer
publication or deployment was performed for this follow-up.

## Model-assisted planning and targeted improvements

**Plan files with selected model** turns the current description and application
type into a bounded public plan: file paths/purposes, architecture summary,
observable acceptance checks and limitations. The returned file list fills the
editable file-plan field. Creating a project with those unchanged inputs stores
that plan with the project; editing the description, type or paths means the
manual inputs are used instead of silently attaching a mismatched plan. No new
approval step is involved. If inputs change while the model is planning, the
newer inputs are preserved instead of replaced by the late result.

Public plans are carried into generation and retained in the export manifest.
A model plan is advisory: acceptance statements are not executable tests or
proof that the requested behavior exists. A custom file plan may contain empty
placeholders until implementation generation; JSON placeholders are initialized
as `{}` so the project can be saved and edited. Only the built-in default file
sets are the runnable starters covered by template-execution tests.

**Implement requested change** accepts a change description and explicit existing
file paths. Only selected files are sent as editable targets; the rest remain
read-only context. The result becomes a fresh revision. It requires the current
revision identifier so a delayed request cannot overwrite a newer owner edit.
Add new files using the file tools before selecting them for model generation.
This supports iterative app development without a full-project rewrite.

CLI equivalents:

```sh
python application_cli.py --session owner plan utility "Summarize a CSV file" --model "Your configured coding model" > plan.json
python application_cli.py --session owner create utility "Summarize a CSV file" --plan-file plan.json
python application_cli.py --session owner change APPLICATION_ID --model "Your configured coding model" --current-revision CURRENT_ID --path app.py --path test_app.py --instruction "Handle empty CSV files and add a regression test"
```

Plans are limited to 16 portable files, with bounded descriptions and acceptance
statements. Existing 16 KiB source-context and 8,000-character composed request
limits apply to planned generation too; shorten the description or plan if the
combined request exceeds them. This is not an unlimited repository planning
agent. Plans do not supply shell commands, dependency installation, or deployment.

Latest regression results: **558 Python tests successful (3 skipped)** and **76
browser tests passed**. Model planning and targeted generation are exercised
with synthetic model responses; no real coding-model quality claim is made.

## Improving coding quality

Application generation and targeted changes now receive a small **authored coding
rubric**, selected for CLI, utility or web work. It emphasizes complete behavior,
consistent APIs, deterministic tests, edge/error cases, Unicode, cleanup and
explicit dependency assumptions. This is inference-time guidance, not model
training or a downloaded coding dataset. Default starter tests now include normal,
empty, whitespace and Unicode/internal-spacing examples. They test the starter's
contract, not arbitrary owner requirements.

Opening a project computes an **advisory quality report** without running its
code. The report highlights empty files, possible stubs, starter markers, silent
exception handlers, obviously weak constant assertions and missing Python test
files/instructions. It inventories Python imports and supplies the rubric. These
are conservative heuristics with false positives and false negatives, not a
quality score, security certification, test coverage measurement or type checker.
The report appears in **Coding quality evidence and guidance** and in exports.

Test evidence now records the exact source-content digest as well as the revision.
The report marks old/unbound evidence stale rather than presenting it as a current
pass. Manual changes inside an existing revision are detected by this comparison.
A digest cannot prove the runner environment, prevent concurrent changes by other
local users, or turn self-authored tests into independent validation.

**Automatic repair now keeps test paths read-only**, using them as context while
repairing implementation files. This reduces the chance that the repair loop
"fixes" a failure by weakening its tests. Explicit targeted changes can still
revise tests when the owner requests that work. No new approval prompts were added.

**Review with selected model (fresh context)** submits the request, public plan,
complete bounded source, static findings and summarized test evidence to a fresh
model request. It records an advisory verdict and concerns, bound to source digest
and revision; any new revision clears the latest review. For a different reviewer,
select another configured coding-capable model before requesting review. Fresh
context does **not** imply an independent model, and model approval is not proof.
Oversized review context is reported as uncertain, not silently truncated.

```sh
python application_cli.py --session owner quality APPLICATION_ID
python application_cli.py --session owner review APPLICATION_ID --model "Your configured reviewer model"
```

### What most improves the odds in practice

| Ingredient | Practical use | Remaining limit |
| --- | --- | --- |
| Strong coding model | Use a capable configured model on a registered workstation when the Pi cannot host it well. | Model quality was not benchmarked here; more tools cannot compensate for all model weaknesses. |
| Precise acceptance examples | Include real input/output pairs, malformed inputs and expected errors in the description or project tests. | A vague request cannot yield independently verified fulfillment. |
| Existing project context | Keep relevant interfaces, manifests and tests in the project; unselected files are read-only context for targeted changes. | Current source-context bound is 16 KiB; split larger work deliberately. |
| Isolated execution | Configure a trusted local test image containing known dependencies; run tests and inspect actual failures. | Static checks and REA do not replace runtime tests; real Docker workloads remain unverified here. |
| Independent review | Use a different capable model where available and inspect its concrete concerns. | Two models can share mistakes; meaningful owner/reference tests remain valuable. |
| Verified dependency documentation | Check APIs against documentation for the exact installed version; preserve relevant examples as project references. | No web retrieval, package installation or documentation scraping was enabled by this change. |

No model weights, external training corpus, Ruff/Pyright installation or automatic
network retrieval was added. Optional REA remains static JavaScript inspection,
not a correctness oracle. Real-model before/after task evaluation is needed to
quantify improvement; test-suite success alone does not measure coding quality.

Validation for the quality follow-up: **568 Python tests successful (3 skipped)**,
**77 browser tests passed**. Regression coverage includes weak/stub detection,
source-bound test/review evidence, stale manual edits, read-only tests during
repair, advisory review parsing and oversized-context uncertainty. Changes remain
local; installers have not been republished.
