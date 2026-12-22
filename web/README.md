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
