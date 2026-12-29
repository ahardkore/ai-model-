# Settings and Configuration

Rule of thumb: **everything operator-facing is in the dashboard**. You
should never need to edit a config file by hand or set an environment
variable to run Grove well. This page maps where things live.

## Conversation settings → JSON config files

Three owner-edited files, all manageable from the settings menu:

- `settings.json` — models, web access, profiles, knowledge, hardware
  options, the App settings (below), the main-machine designation and
  the data folder. Saved values win over launch-environment values.
- `improvement.json` — the autonomous-development plan (model, tasks,
  planner switches, budgets).
- `commands.json` — spoken-command phrases.

Saves are validated per key and revision-checked: an invalid value is
rejected with a reason and the file is left untouched. Generated state
(ledgers, reports, job folders) is deliberately not editable here.

## App settings (the `environment` section)

Twenty-five runtime settings that used to be launch environment
variables now live in `settings.json` under `environment`, edited in
the App settings panel (saved values are applied to the running process
immediately where safe; entries read only at startup are labelled
**restart**). Removing a value restores whatever the launch
environment provided. Groups:

| Area | Settings |
| --- | --- |
| Machine & profile | `GROVE_PROFILE`, `GROVE_PROJECT_ROOT`, `GROVE_IDLE_AUTONOMY` |
| Browser | `GROVE_BROWSER_EXECUTABLE`, `GROVE_BROWSER_NO_SANDBOX` |
| Speech cache | `GROVE_SPEECH_CACHE` |
| Code tests | `GROVE_CODE_TEST_IMAGE` |
| Ollama | `GROVE_OLLAMA_HOST`, `GROVE_OLLAMA_PORT`, `GROVE_OLLAMA_ROOT`, `GROVE_OLLAMA_TIMEOUT`, `GROVE_OLLAMA_KEEP_ALIVE` |
| Idle & timeouts | `GROVE_MODEL_IDLE_SECONDS`, `GROVE_WORKER_TIMEOUT` |
| Performance | `GROVE_INFERENCE_THREADS`, `GROVE_BACKGROUND_NICE` |
| Server & network | `GROVE_ALLOWED_HOSTS`, `GROVE_BIND_HOST`, `GROVE_HTTP_SLOTS`, `GROVE_EVENTS_PORT` |
| Reading & research | `GROVE_PDF_PAGE_LIMIT`, `GROVE_FETCH_MIN_INTERVAL`, `GROVE_ZIM` |
| Secrets | `GROVE_BRAVE_SEARCH_KEY`, `GROVE_PREVIEW_TOKEN` |

> **Secrets warning:** the two secret values are stored as plain text in
> `settings.json` on that machine (the file is written private, mode
> 0600). Never commit or share `settings.json`. Handover bundles redact
> both automatically.

A few things intentionally remain environment-only: cluster worker
tokens (referenced by name in the inventory), idle-runner switches, and
AI-accelerator toggles. `python grove_doctor.py` reports the effective
value of every App setting, showing when `settings.json` is winning.

## Main Grove machine

The dropdown mirrors the cluster inventory: this machine plus every
enrolled worker, with live role labels (`(main)`, `(worker)`). Choosing
another machine designates it coordinator — Grove does not move itself;
see [Workers and Clusters](Workers-and-Clusters.md#choosing-the-main-machine).

## Data folder

`data_root` in `settings.json` (panel field **Data folder**, restart
required) chooses where generated state lives. See
[Storage and Data](Storage-and-Data.md).

## Preview mode

```sh
python dashboard.py --preview
```

Serves a disposable demo over HTTPS: separate preview database and
preview data folder, no peripherals, no local model scan. Sign in as
`grove` with a strong password chosen via `GROVE_PREVIEW_TOKEN` (App
setting or environment). Sessions are shared — one common room, not
per-user isolation — and credentials must never be typed over plain
HTTP. See [How Grove Works](How-Grove-Works.md#preview-mode).

## Full reference

Every setting, its range, and its default is documented in
[docs/USER_SETTINGS.md](../docs/USER_SETTINGS.md).
