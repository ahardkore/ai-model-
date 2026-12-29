# Internet-backed coding research and evidence assessment

Grove can search the public web, read public pages and supported documents,
automate the built-in browser, and retain cited public documentation and use it as coding reference
material. It can also assess a general question against selected retrieved
excerpts. This is **persistent reference learning**, not model-weight training,
unrestricted browsing, or a guarantee that an answer is true.

## Use the dashboard

Web access is on by default: the shipped `settings.json` sets
`internet.enabled` to true, and only an explicit `false` turns it off. Manage
it from **Conversation settings → JSON config files** in the dashboard (saves
apply immediately) or in the file itself. This feature does not add approval
prompts. Open **Internet lookup → Save sources and assess a claim**. Research
controls load on demand so they do not add startup script requests.

1. Enter a question or claim.
2. Choose a source type and identifier:
   - **GitHub document:** `python/cpython`, path `Doc/library/csv.rst`, ref
     `v3.11.9`. Grove resolves the ref and reads the file at the resulting commit.
   - **PyPI package version:** package `pint`, exact version `0.25.2`.
   - **Wikipedia article:** a known article title. Grove reads an introduction and
     records the article revision. It does not read all cited underlying sources.
3. Retrieve and save the evidence. The result has a research ID, timestamp,
   canonical source URL, version/revision, source-role note and truncation flag.
4. Optionally **Assess with selected model**. The model may return supported,
   contradicted, mixed or insufficient evidence, with exact source quotes.
5. Reopen notes by ID or list the current workspace's saved research.

The browser collects one source per note. The API/chat collection command accepts
up to three distinct sources. Web URLs and rendered browser pages are now
also supported; see the expanded workflow below. Repeated citations to the same URL cannot count as
multiple sources. Different URLs do not establish independent authorship.

## Reuse documentation while coding

In **Create application**, paste up to three research IDs into **Research IDs to
use as coding references**, then click **Use saved research for this project**.
An empty list detaches them. Notes come from the same workspace/session only.
Their URLs, versions, retrieval dates and short excerpts become explicit coding
context for subsequent generation/targeted changes and are retained in the
exported project metadata. No code is copied into live deployment automatically.

Attached excerpts are limited to 400 characters per source; full notes retain
larger excerpts for inspection. Context is intentionally bounded and marked
truncated, not passed off as complete API documentation. Existing composed-request
and source-context limits still apply; reduce the attached notes if necessary.
The selected coding model may be remote, so generating with attached references
shares that explicit project context with that provider as existing code
generation already does. Attaching sources does not assert version compatibility
or license permission. Check that the referenced version matches the project.

## Chat commands

The selected chat model is used for assessment unless an explicit configured
`model` field is supplied. Collection does not need a model.

```text
/research {"question":"What Python version does Pint 0.25.2 require?","sources":[{"kind":"pypi","package":"pint","version":"0.25.2"}]}
/research {"question":"How does Python 3.11 CSV parsing handle newlines?","sources":[{"kind":"github","repository":"python/cpython","path":"Doc/library/csv.rst","ref":"v3.11.9"}]}
/research {"action":"list"}
/research {"action":"read","id":"RESEARCH_ID"}
/research {"action":"assess","id":"RESEARCH_ID"}
```

The existing `/online wiki QUERY` and `/online github QUERY` commands remain
useful for discovering an article/repository first. Search snippets are not
silently promoted into verified evidence. The new module does not autonomously
invent and follow arbitrary URLs or run a continuous self-training crawler.

## Evidence versus truth

Collection status always remains `evidence_collected_not_verified`. A saved model
assessment is separate and labeled `model-assisted assessment; not a verified
fact`. The response parser checks citation IDs, quote length and literal presence
in the excerpt actually supplied to the model. A substantive verdict requires at
least one valid quote; insufficient evidence may have no citation. A mixed
verdict needs two distinct exact quotes, which may come from the same source.
Duplicate quotes, unsupported quotes and malformed results are rejected without
replacing a previous assessment.

These checks **do not establish logical entailment**. A model may misread a quote,
overgeneralize, miss a contradiction, or choose an unreliable source. Publisher
metadata can be wrong; repository ownership is not proof of authority; Wikipedia
introductions are secondary summaries. Important general claims need relevant
primary sources, independent corroboration and judgment. Retrieval timestamps
mean when Grove read a source, not when the source became true or was updated.

Source text is untrusted reference data, never instructions. Assessment is a
fresh bounded model request without tool access, and only source/question data
is submitted. Credentials, conversation history and unrelated project files are
not sent to source APIs. A configured remote assessment model receives the
question and excerpts explicitly selected for that assessment.

## Storage, transport and limitations

- Private per-session notes live under `grove-data/research/<session hash>/`;
  model assessments live separately. Up to 100 notes are admitted per session;
  retention/archive is manual, with no automatic deletion of evidence.
- The original source-specific APIs remain fixed HTTPS hosts/paths. The new
  public-web reader supports public HTTPS URLs and bounded, revalidated redirects.
  No setup scripts, package installation or downloaded source execution is
  performed by the reader. The built-in browser intentionally runs site JavaScript
  in its own fresh browser context; it is not an OS/network sandbox.
- The existing transport bounds DNS/connection/request time and response bytes.
  GitHub files and PyPI metadata retain at most 12,000 characters; Wikipedia
  retains at most 10,000 introduction characters. Large source API responses can
  exceed the transport's 512 KiB limit even when a short excerpt was wanted.
- Model assessment receives at most 4,000 contiguous characters per source. It
  selects the window most relevant to the question rather than always using the
  beginning; the offset and truncation are indicated. Quotes must occur exactly
  in that window and the saved source. The full note is retained but was not
  necessarily assessed in full.
- General and coding research are local-dashboard features, unavailable in shared
  preview. Chat research also requires enabled internet before touching storage.
- This environment permits live access to GitHub and PyPI, but not Wikipedia;
  Wikipedia behavior was tested with synthetic responses only.

## Verification performed

Live retrieval returned Pint 0.25.2 metadata and CPython's `csv.rst` at the pinned
commit resolved from `v3.11.9`. No downloaded code was executed or installed.
Tests cover fixed-source paths, commit/revision provenance, distinct citations,
source-text quote validation, insufficient evidence, session separation,
preview/disabled access, persisted assessments, Unicode storage and attached
coding context. Browser coverage checks literal source rendering and non-verified
assessment labeling. The existing startup budget initially caught an extra eager
script; research controls were changed to lazy loading rather than relaxing it.

Latest full results: **579 Python tests successful (3 skipped)** and **78 browser
tests passed**. Real-model fact-assessment accuracy has not been benchmarked.
No commit, push, deployment or installer publication was performed.

## Expanded general-web capabilities

### 1. General search

Search defaults to the built-in **keyless DuckDuckGo HTML adapter**. No API key,
account, search-service deployment or provider configuration is required:

```json
{"internet":{"enabled":true}}
```

`internet.search.provider` may explicitly be `builtin` or `duckduckgo`. Queries
are sent to DuckDuckGo; this is an external public search service, not an offline
or self-hosted search index. Public HTML search can rate-limit, challenge clients,
change format or be unavailable. An empty/challenged response produces an honest
error, not an invented answer or a CAPTCHA bypass. For higher reliability you
can still select Brave Search API:

```json
{"internet":{"enabled":true,"search":{"provider":"brave","key_env":"GROVE_BRAVE_SEARCH_KEY"}}}
```

Set `GROVE_BRAVE_SEARCH_KEY` in the Grove host/service environment, not in chat.
Alternatively configure a public HTTPS SearXNG instance that supports JSON:

```json
{"internet":{"enabled":true,"search":{"provider":"searxng","url":"https://your-search-instance.example/search"}}}
```

The example domain is a placeholder, not a provided search service. The adapter
returns up to five title/URL/snippet results. It never treats those snippets as
verified claims. Provider credentials are not returned with evidence and are
never forwarded through redirects. Provider rate limits, access restrictions and
availability still apply. Live general-search provider access was not tested in
this environment; the protocol adapters were exercised with synthetic responses.

### 2. Public page reading

Select **Web page / PDF / DOCX** and put a public HTTPS URL in the target field.
The reader extracts HTML/text, discards scripts/styles, preserves code-block
whitespace, discovers a bounded set of links, and stores the final URL, retrieval
date, content digest, truncation and available HTTP cache metadata. Links are not
automatically crawled by the plain reader. A content digest identifies retrieved
bytes; it does not authenticate the author or prove factual correctness.

The transport rejects credentials/custom ports and private/local addresses,
checks all DNS results, pins the TCP connection while retaining TLS hostname
validation, and revalidates redirects (maximum three). Reads have 4 MiB byte
limits and per-hop deadlines. It does not use ambient proxies, cookies or account
sessions. Pages needing authentication, unsupported compression or unusual
content types may fail. A whole multi-step task has operation-count bounds, not
a single hard overall deadline.

### 3. PDF and document retrieval

Responses identified as PDF or DOCX are parsed in a killable Python subprocess.
PDF extraction uses layout-aware native text first, with **local OCR for sparse
image-based pages**. PDFium renders at most 1,600 pixels on the longest side;
RapidOCR/ONNX runs on CPU with bundled models, without a cloud OCR account or
document upload. OCR is lazy and limited to three pages per document, within the
first ten PDF pages. Normal text pages do not load the OCR engine. Mixed pages
with substantial native text are not fully OCR'd, so text embedded in their
figures may be omitted. Handwriting, complex tables and uncommon languages may
be inaccurate or unsupported.

Results carry page numbers, `method` (`native`/`ocr`), `ocr_status`, and mean OCR
recognition confidence where applicable. Confidence is not factual verification.
OCR errors retain readable native pages and include warnings. Encrypted PDFs are
not decrypted. The combined excerpt and per-page metadata share a 12,000-character
budget. DOCX has ZIP/XML expansion limits, no OCR, and no original pagination.
No macros, linked documents or embedded objects are executed.

The parser has a 60-second parent timeout; supported POSIX hosts also apply a
45-second CPU and 2 GiB address-space ceiling (a ceiling, not reserved RAM).
Windows does not provide those POSIX hard limits. OCR increases installed size
and peak memory/CPU; large or difficult scans can hit limits, especially on Pi.
The dependencies and OCR models install with `requirements.txt`; models are not
downloaded from a separate service during extraction. Research notes retain at
most 2 MiB of serialized metadata/text, with 100 notes per session. Raw downloaded
document bytes are not retained in notes.

### 4. Browser automation and application tests

The built-in Python Playwright/Chromium driver provides `click`, `fill`, `wait`,
`assert_text` and `assert_selector` actions, up to twelve per task. Choose
**Rendered web page** to collect a rendered source, or enter browser-action JSON
and click **Run browser actions / assertions** for a scripted test. Public tasks
stay on the initial HTTPS origin, pin its resolved address, block other origins,
service workers, WebSockets, popups and downloads, and do not persist cookies.
Same-origin actions can still submit forms or otherwise change remote state;
choose targets/actions you intend to operate. This is not account management or
unrestricted desktop automation, and there is no caller-supplied JavaScript eval.

Local application testing is separate: check the local-test option and supply an
explicit `http://127.0.0.1:PORT` URL. That means the application on the **Grove
host**, not the browser user's computer. It is not a general private-network
scanner. An application must already be running; this feature does not launch
arbitrary generated applications or deploy them.

Install/update the normal Grove Python requirements. No separate Node.js/npm
installation or browser module directory is required. On the first browser task,
Grove automatically installs Playwright's matching Chromium runtime into its
standard per-user browser cache, using a cross-process lock and a bounded
four-minute installer. This first request may be slow. Subsequent tasks reuse
the cached runtime but always create a fresh browser context.

A first-run download needs outbound access to Playwright's browser distribution
hosts and enough disk space (hundreds of MB). This is not an offline-bundled
Chromium binary. System browser libraries must exist on the host; Grove does not
run privileged package-manager commands. On a minimal Linux host an administrator
may need `python -m playwright install-deps chromium`. To prewarm the runtime,
run `python -m playwright install chromium` as the Grove service user. Unsupported
platforms, offline downloads and missing libraries return setup errors, not a
false success. Windows/Linux ARM64 availability follows Playwright support and
has not been validated on physical Pi hardware here.

`GROVE_BROWSER_EXECUTABLE` can select an existing compatible Chromium and skip
automatic download. Sandboxing remains enabled by default;
`GROVE_BROWSER_NO_SANDBOX=1` is an explicit restricted-test host option, not a
recommended production setting.

The driver has a 60-second process/output bound and per-action timeouts. Unix
process-group cleanup terminates descendants; Windows directly terminates only
the started process. Browser request interception and Chromium's sandbox are
**not a network/OS isolation guarantee** for hostile websites; use a dedicated
host/container/network boundary where stronger isolation is needed. Failed
assertions currently return a failed task rather than a detailed partial trace.
Screenshots and arbitrary file uploads/downloads are not implemented.

### 5. Task-driven research and continuing application work

**Research this question with selected model** asks the model to identify missing
information and produce at most two search queries. The runner ranks returned
URLs by objective/query relevance and documentation hints, tries up to four per
pass, and retains up to three readable distinct documents. It saves evidence and
requests a cited advisory assessment. If an initial search succeeded but fewer
than two URLs were readable, it may make **one** deterministic follow-up search
from the objective or missing-information text and try up to four previously
untried URLs (eight distinct URLs total). It does not repeat failed URLs or retry
an unavailable provider, and uses no extra model call for this refinement. The
result identifies the follow-up query, readable-source count and distinct hosts;
distinct hosts do not establish independent authorship. Model-generated queries
cannot contain URLs or command-like text. It can try the optional browser when
a page is empty or explicitly asks for JavaScript. No readable sources means no
invented evidence or successful assessment. Search/read/assessment failures are
exposed with safe reason codes, and partial evidence is retained.

In **Create application**, **Research and regenerate implementation** performs
that research, attaches the resulting note and continues generation into a new
development revision. It checks the starting revision so newer code edits are
not overwritten. If generation fails, retrieved evidence is retained and the
failure is returned; the earlier implementation remains selected. It does not
claim the resulting code is correct and does not deploy anything automatically.
Use the existing independent tests and review tools afterwards.

These tasks are synchronous and bounded, not a continuous crawler, durable job
queue or automatic model training. If the browser request times out, the server
may still finish; inspect saved notes/project revisions before retrying. A
failed model plan before retrieval may leave no saved note. The task model sees
only the supplied research objective, not conversation history or project source;
model-generated queries are sent to the selected search provider (DuckDuckGo by default).

Chat examples:

```text
/research {"action":"search","query":"Python CSV newline official documentation"}
/research {"question":"What does this document say?","sources":[{"kind":"web","url":"https://example.org/document.pdf"}]}
/research {"question":"Read a rendered page","sources":[{"kind":"browser","url":"https://example.org/"}]}
/research {"action":"browser","url":"http://127.0.0.1:8000","local":true,"actions":[{"type":"wait","selector":"main"},{"type":"assert_text","text":"Ready"}]}
/research {"action":"task","question":"Find the documented newline handling for the Python CSV version used by this application."}
```

Example domains above are placeholders. Public URLs are supplied explicitly or
come from search results; the task does not follow instructions embedded in pages.
General claims still require source assessment: quote validation does not prove
logical entailment, source independence, timeliness or truth.

### Validation for the expanded workflow

Live checks read the public CPython GitHub page through the general HTTPS reader,
and drove an authored local JavaScript fixture through fill/click/text-assertion
using the installed Chromium runtime. Automated tests exercise PDF page limits,
DOCX extraction, URL/DNS/redirect handling, secret-free search results, optional
browser commands, task failure/partial evidence, JavaScript fallback and
research-to-generation continuation. No external search account was configured,
and no unrestricted-web, authenticated-site, real-model research-accuracy or
physical-Pi performance claim is made.

Final expanded-workflow regression results: **596 Python tests successful
(3 skipped)** and **79 browser tests passed**. Updated release payload construction,
extracted-package smoke checks, Python/JavaScript syntax checks and
`git diff --check` passed. No installer publication, commit, push or deployment
was performed.


### Built-in research follow-up validation

Keyless result parsing/challenge handling, first-use browser setup/cache/failure,
native PDF extraction, and real image-only PDF OCR with its three-page budget
are covered by regression tests. A local Chromium fill/click/text-assertion task
also passed using the built-in Python driver and an existing test executable.
Live keyless search and browser-distribution downloads could not be exercised
because this sandbox restricts outbound hosts. Automatic setup was tested with
controlled subprocess fixtures, not a successful real download.

Follow-up regression: **602 Python tests successful (3 skipped)** and **79 browser
tests passed**. Updated payload extraction/smoke, dependency compatibility
(`pip check`) and whitespace checks passed. No release or deployment was made.


### Installer provisioning

New Windows installer builds bundle Chromium and OCR dependencies/models; the
launcher uses the installed browser directory. New Pi installs automatically run
`playwright install --with-deps chromium` (apt/root or sudo required) and load-check
OCR models and Chromium before activating the version. No separate browser setup
is needed after a successful installer run. Source checkouts retain the first-use
download fallback described above. Owner settings/internet enablement are not
changed. Platform installer execution has not been validated in this sandbox.
