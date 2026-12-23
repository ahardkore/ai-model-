# Dashboard frontend

No bundler, framework, CDN, or Node runtime is required to run Grove.

| File | Responsibility |
| --- | --- |
| `../dashboard.html` | Semantic markup, section shortcuts, dialogs and templates |
| `dashboard.css` | Shared visual layout, control styles and responsive rules |
| `shared.js` | DOM helpers, workspace name, JSON API and file downloads |
| `dashboard.js` | Chat, document tools, training, model setup, jobs and status scheduler |
| `workspace.js` | Tasks, notes, history, backups, reminders and device charts |
| `coding.js` | Code inspection, proposal review, recovery and test controls |
| `writing.js` | Document editor, passage review, imports and exports |
| `writing_recovery.js` | Opt-in, debounced, workspace-scoped browser draft copies |
| `editor_loader.js` | On-demand authoring-script loading, status and retry control |
| `navigation.js` | Chat / Library / Training / Workspace / System shortcuts and focus |
| `bootstrap.js` | Event wiring, initial workspace selection, job reconnection and first requests |
| `../dashboard_assets.py` | Exact asset allowlist and canonical script load order |

Scripts are **classic deferred scripts** in this explicit order:
`shared → dashboard → workspace → editor_loader → navigation → bootstrap`.
Coding is loaded on first use; Writing loads recovery support, then its editor,
only when opened. Optional files remain explicitly allowlisted by the server.
Existing inline controls still use shared globals such as `$`. Do not switch
individual scripts to ES modules without replacing those handlers and explicit
cross-feature references. Avoid new top-level network requests in feature files;
`bootstrap.js` starts recovery/status/history only after every feature is ready.
Feature files may register handlers and initialize their controls during loading.

Shared primitives must stay feature-neutral: `apiRequest()` is used by model
setup and coding; `downloadFile()` is used by preparation and writing. Shared
state remains intentionally explicit, not hidden behind a new framework. The
remaining model/training/document behavior in `dashboard.js` can be extracted
incrementally under the same browser regression suite.

## Serving

`dashboard.py` serves only the explicit `/assets/…` URLs in `dashboard_assets.py`,
using `StaticPage` for MIME types, gzip and ETag revalidation. Authorization
precedes both page and asset access. Request paths are never joined to a local
directory. Deploy the `web/` directory together with `dashboard.html` and the
Python code; opening HTML directly from disk is not a supported launch mode.

## Request and response policy

Status requests use `/status?details=0` with Studio closed, and the legacy full
`/status` shape with Studio open. Lightweight data updates preview/running state
without accessing missing curve/lineage fields. An open action chains a full
refresh if a lightweight refresh is already in flight.


`shared.js` owns `requestJSON()` and `apiRequest()`: deadlines cover parsing
as well as fetching, preserve external abort signals, classify retryable
transport/status errors, and never replay a request. Timeouts warn that a
server-side operation may still finish. Long uploads and pack installs opt into
longer deadlines; status and reminders retain their existing shorter budgets.

`pollJob()` alone retries an explicit allowlist of **status-check** actions,
with three consecutive retries and bounded exponential backoff. It preserves
recovery IDs on exhausted transient failures and rejects malformed status
responses. Never extend that retry allowlist to submission/cancellation actions.

`workspace.js` guards responses with request, panel and workspace identity.
Closing/reopening invalidates old work without letting a queued close event
invalidate the new panel. Late errors are guarded too. These checks suppress
stale rendering; they are not server-side cancellation or authorization.

## Navigation

The five navigation buttons are shortcuts, **not ARIA tabs or separate pages**:
Chat focuses the composer; Library opens the document panel; Training opens
Studio at the training section; Workspace opens tasks; System opens device
health/diagnostics. System displays device-wide scope and does not fetch private
workspace records until a workspace section is selected. Existing controls remain accessible. Library/reference and
calculation tools have separate named sections. Opening Library is document
retrieval, not model training. Dialogs keep their native Escape/focus behavior.

## Checks

```sh
for file in web/*.js; do node --check "$file"; done
npm run test:browser
python run_tests.py
```

The browser fixture serves the same external assets as the application. Tests
cover section navigation at desktop and mobile widths, keyboard activation,
job recovery, private workspace actions and slow-request handling.

Optional formatting during development (not a runtime dependency):

```sh
npm exec --yes --package prettier@3.4.2 -- prettier --write \
  dashboard.html web/dashboard.css web/*.js
```


## Writing recovery

Recovery is opt-in per workspace and browser origin. `writing_recovery.js`
uses one versioned localStorage record per encoded workspace name and a
one-second debounce, with close/pagehide save attempts. It never restores data
or sends it to the server automatically. A loaded recovery copy is held pending
explicit Restore/Delete so typing does not immediately overwrite it. Record
size, field types and editor limits are validated before restore/save. Storage
failures keep editor text intact and show a manual-backup warning. Controls
allow deletion of corrupted records too.

The writing editor remains bound to its originating workspace while a request
is in flight. Switching later can save the opted-in old copy, requires
confirmation for nonempty text, and starts an empty editor for the new scope.
This is recovery, not durable storage, encryption, authentication or multi-tab
coordination; verified downloaded backups remain necessary.


## Optional editor loading

`editor_loader.js` keeps each asset/feature load promise for the page lifetime.
Concurrent open requests share a load, successful scripts execute only once,
and network failures permit retry. UI loading waits time out after ten seconds,
but the underlying asset remains registered: a late response cannot trigger
redeclaration of the same globals on retry. Late loading never automatically
opens an editor after the user has seen an error; another open action is needed.
Writing's recovery dependency loads before its controls are initialized.

Initial markup contains editor dialogs, but optional editor JavaScript and its
handlers are absent until first use. Core chat/history/status don't depend on
those scripts. There is still no bundler or Node runtime deployment dependency.


## Real-server browser tier

`browser-tests/server.spec.js` launches `browser-tests/live_server.py` with real
Assistant/Studio/HTTP handlers and an ephemeral loopback port. Its databases and
Studio directory live in a disposable temporary directory. The production
preview Basic-auth and origin checks are enabled (the fixture password is for
testing only); no routing interception or authentication overrides are used.
Tests cover actual assets/gzip/ETags, lazy-script loading, API validation, a local
calculator turn, history isolation and rejection of unauthenticated requests.
The child is stopped and its temporary data removed after the suite. Install
Python runtime test dependencies as well as Playwright before this tier.
`GROVE_TEST_PYTHON` can select the interpreter; otherwise `.venv/bin/python`
when present, then `python3`, is used. CI installs both dependency sets.

Internet controls in Library require per-search confirmation and use the normal
chat request path. The backend remains the authority for the internet opt-in;
preview state disables the search button. Source text is displayed with the
same textContent-only rendering as other answers, not injected as HTML.


## Deferred Studio control setup

Training dimension inputs, preset/input handlers and the initial parameter
estimate are initialized once when either Studio launcher is first used.
Ordinary chat startup does not construct those inputs or calculate that estimate.
Reopening Studio preserves edits and does not duplicate controls. Existing
lightweight status updates, job recovery and chat behavior are unchanged.
This reduces eager browser work; no target-device timing improvement is claimed.

Saved-job recovery reserves its controls immediately, but waits to send its
initial polling requests until an animation frame followed by a timer task.
Status and history requests start first. A 250 ms timer fallback permits recovery
when animation frames are suspended; it is not a wait for history/status to
finish. Recovery keeps the saved job's original session and does not replay job
creation requests. Active operations started by the user are not deferred.

## Additional startup delivery safeguards

- Writing and Coding dialogs live in inert templates until their first launch.
  The loader hydrates each once before loading scripts; retries reuse that DOM.
  Studio/Hub markup remains eager because existing recovery/status handlers use it.
- `dialog.css` contains shared dialog presentation. It downloads with print media
  without blocking the chat shell, and switches to screen presentation on first
  interaction or a programmatic launcher. Core layout/responsive styles remain
  in `dashboard.css`.
- Production HTML references content-versioned asset URLs. Versioned assets are
  process-lifetime snapshots with private immutable browser caching; their
  server routes still require authentication. Unversioned compatibility routes
  retain revalidation. Restart the server after editing frontend assets so the
  shell and snapshot versions update together. API/history responses remain
  no-store. This trades a small, bounded asset read/snapshot at server startup
  for fewer transfers/revalidation round trips on repeat visits.
- Initial chat responses were already limited to six turns. The new earlier
  messages control uses six-turn ID-cursor pages, prepends text-only bubbles,
  and discards results after workspace/main-conversation changes. No saved
  conversation data is truncated or removed by pagination.
- Real-server tests enforce deliberately generous ceilings: 15 seconds to chat
  readiness, 10 initial script/link resources, and 150 KiB encoded resource
  bodies. They also ensure editor scripts/DOM and Studio inputs are absent from
  initial active state. These are CI regression guards, not Pi benchmarks or
  measured speedup claims. Initial HTML itself still contains template text.

The Electronics topic uses the data-only `electronics_catalog.py` catalog
returned by the existing authenticated `/stem` endpoint. It is fetched on panel
open, not initial page load. Labels/examples/hints are rendered with DOM text
APIs; calculation submissions remain explicit `/science electronics` requests
through normal chat/session handling. The backend—not catalog hints—is the
source of input validation. Catalog unit tests execute every example against
the real calculator, and a real-server browser test covers loaded-divider input
and results without route mocks. No additional eager script is introduced.

STEM feedback: `stemFeedback` is an alert region separate from the operation's
assumptions/hint. Required-field validation does not replace backend validation.
Blank inputs are rejected locally; backend unit/domain/range failures remain
visible in chat and do not reset calculator fields. The on-demand catalog uses
one in-flight request, validates base/optional catalog shapes, and clears failed
loads for an explicit close/reopen retry. No model request is retried as part of
catalog recovery. Browser coverage includes malformed-catalog recovery, retained
values, local blank-input rejection and real-server unit-error correction.
