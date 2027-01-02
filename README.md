# Grove

Grove is a local AI assistant that runs entirely on hardware you own — a
single-board computer, a laptop, a desktop, or a small cluster of them
working together. There is no cloud account and no subscription: models,
documents and chat history stay on your machines, and Grove keeps working
with the network cable unplugged.

Grove is designed for modest hardware. A Raspberry Pi 5 makes a capable
coordinator, a desktop GPU makes a fast inference worker, and even a
Raspberry Pi Zero W can serve lightweight models and tools. Bigger
machines join the same dashboard and contribute what they are good at.

## What Grove does

- **Chat** with models running locally (built-in native models, Ollama,
  LookAtMyQuant `lamq serve`) or on other machines in the cluster — model
  choice and routing happen per request, and boards refuse models they
  cannot run instead of failing. LAMQ's disk-streamed, preset-capped
  builds (and `--backend lamq` workers) keep large models out of a small
  coordinator's RAM entirely.
- **Answer from your own material**: documents and PDFs you add to the
  index, plus 50 bundled reference collections (encyclopedia, manuals,
  science and more) that work fully offline.
- **Remember in plain files**: a layered, inspectable context memory of
  markdown folders under your data folder, loaded within an explicit budget
  so small local models do not re-read whole transcripts on every question.
  You can read and edit every leaf from the dashboard, tidy old notes, and run
  a multi-stage job (`/icm brief`, `/icm run`, `/icm check`) with each stage
  seeing only its own contract. Workspaces come in five shapes - pipeline,
  record library, knowledge bundle, context map, system map - and a bundle's
  quotes are checked against its raw sources. `/icm ingest` fills them from the
  databases Grove already keeps (notes, `/teach` answers, work items, chat
  turns, installed packs, indexed documents), and notes written by the model
  pass a fact gate before they can be called verified; see
  [docs/ICM_MEMORY.md](docs/ICM_MEMORY.md).
- **Build with Grove**: create and run small applications, inspect and
  edit code, run tests, and optionally enable the REA coding agent from
  the dashboard.
- **Improve over time**: a supervised autonomy loop drafts changes in its
  own code and configuration, tests them, and keeps only what passes. It
  runs within dashboard-set limits and stops the moment it is paused.
- **Grow across machines**: one coordinator plus any number of enrolled
  workers (up to 16), shared model tags, one dashboard. The main machine
  can be redesignated in settings, and the whole installation can be
  moved to another machine with a verified handover bundle.
- **Sense and speak** (opt-in, supported hardware): offline voice,
  camera snapshots, and small status widgets on Pi-class boards.
- **Configure everything in the dashboard.** Models, web access,
  profiles, cluster membership, storage location and 25 runtime settings
  are all edited from the settings panel — no config-file editing or
  environment variables needed for normal use. Generated data lives in
  one data folder that can sit on any mounted drive.

## Quick start

Pick the installer for the platform:

| Platform | Installer |
| --- | --- |
| Windows | `GroveSetup-<version>.exe` from the `grove-v<version>` release |
| Raspberry Pi (64-bit OS: Pi 4, Pi 5, Pi 5 + AI HAT) | the `grove-v<version>` release archive, then `sh install-pi.sh` |
| Raspberry Pi Zero W (original, 32-bit) | the `grove-zero-w-v<version>` release archive, then `sh install-zero-w.sh` |
| From a repository checkout (any of the above) | `sh install.sh` (Pi) — the developer/maintenance path |

The current version is in the repo-root `VERSION` file. Release
installers bundle the models Grove ships and download nothing at install
time, so setup also works offline. Run `install-pi.sh` as your normal desktop
user, not under `sudo`: the script calls `sudo` itself for Chromium system
libraries, and Chromium's sandbox refuses to start as root.

```sh
sh install-zero-w.sh --dry-run   # preview the plan before changing anything
sh install-zero-w.sh             # build + user service, loopback only
sh install-zero-w.sh --lan       # also serve it on your network (no password)
```

After installing, open the dashboard at `http://127.0.0.1:8080` on the
machine where Grove runs (or start it manually with
`.venv/bin/python dashboard.py`). The
[wiki's Getting Started page](wiki/Getting-Started.md) walks through
first launch, the dashboard tour, and common first steps.

> **A note on exposure:** the dashboard has no login in its normal mode.
> Keep it on loopback or behind a trusted network/proxy. The opt-in
> `--preview` mode serves a disposable demo over HTTPS with a token and
> password — see the wiki's Settings page.

## Example setups

These are illustrations, not requirements — Grove adapts to whatever
machines are available.

- **One machine.** A Pi 5 or a laptop runs the dashboard, keeps the
  documents index, and serves a small local model. Everything else
  (knowledge packs, coding tools, voice) works locally.
- **Coordinator + workers.** One machine is the main Grove machine
  (dashboard, routing, storage). Others enroll as workers and advertise
  the models they run: a desktop with a GPU serves the large chat model,
  a laptop runs tests and medium models, small boards answer quick
  questions with lightweight native models. Adding a machine is an
  explicit enrollment step with a shared token — machines never join on
  their own.
- **Low-power boards.** The original Pi Zero W has its own
  inference-only edition (stdlib-only, 512 MB): it refuses training,
  large models and browser research by profile, and says why, instead
  of swapping itself to death. See
  [docs/PI_ZERO_W.md](docs/PI_ZERO_W.md).

If the main machine ever needs to change — a board fails, or a faster
one arrives — stop Grove, run `python grove_handover.py export`, restore
the bundle on the new machine, and start it there. See
[docs/CLUSTER.md](docs/CLUSTER.md#moving-grove-to-another-machine).

## Privacy and control

- Local-first: chat, documents and settings stay on your hardware.
  Internet features (web search/fetch) are settings, on only where
  enabled.
- Workers enroll explicitly with tokens; the cluster inventory stores
  token *names*, never token values, and is safe to share for debugging.
- Secrets entered in the dashboard (such as API keys) live only in the
  private `settings.json` on that machine. Never commit or share that
  file.
- Autonomy is bounded and pausable at any time; paused always wins.
- Grove's data folder can live on any mounted drive, so storage can be
  centralized on one machine while each computer keeps only the program,
  its models and the shipped reference packs.

## Documentation

The [wiki](wiki/Home.md) is the main manual: setup, how Grove works,
workers and clusters, storage, models and training, knowledge packs, a
plain-words introduction to the AI concepts involved, settings,
troubleshooting, and an honest page on what Grove is and is not.

Deeper technical documents live in [`docs/`](docs/):

- [CLUSTER.md](docs/CLUSTER.md) — workers, enrollment, main-machine
  designation, storage, moving between machines
- [LOW_POWER.md](docs/LOW_POWER.md) — running well on small boards
- [PI_ZERO_W.md](docs/PI_ZERO_W.md) — the Zero W edition
- [PI5_AI_HAT.md](docs/PI5_AI_HAT.md) — Pi 5 + AI HAT (Hailo)
- [WAKE_WORD.md](docs/WAKE_WORD.md) — optional hands-free wake word (opt-in;
  the pre-trained models are non-commercial, CC BY-NC-SA 4.0)
- [USER_SETTINGS.md](docs/USER_SETTINGS.md) — every dashboard setting
- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — code layout and test tiers
- [DAILY_IMPROVEMENT.md](docs/DAILY_IMPROVEMENT.md) ·
  [AUTONOMY.md](docs/AUTONOMY.md) — the improvement loop
- [APPLICATION_CREATION.md](docs/APPLICATION_CREATION.md) — building
  apps with Grove
- [FUTURE_OPTIONS.md](docs/FUTURE_OPTIONS.md) — evaluated ideas
  parked for later, with revisit triggers

## Development

Python 3.11 and a C++17 compiler are needed for the test suite:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python run_tests.py
```

The suite uses temporary data and builds a test native binary. A
separate browser regression tier runs in CI (see
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#browser-tests)).

## Credits and licenses

Third-party material keeps its own licenses:

- `countries.json` is a reduced offline extract of
  [GeoNames](https://www.geonames.org/), under CC BY 4.0 — country names,
  codes and nonempty capital names only.
- Evaluation sets include the GSM8K test set (MIT, from the OpenAI
  GSM8K project); see the relevant module docstrings.
- Training helpers (`--qk-norm`, `--relu2`, `--embed-norm`,
  `--scaled-init`) follow the model and initialization choices in
  [nanochat](https://github.com/karpathy/nanochat) (MIT).
- Bundled reference collections carry their source and license in
  `packs/catalog.json`; downloadable chat models (Ollama library tags
  such as Qwen2.5, Dolphin) carry their publishers' licenses — Apache
  2.0, the Qwen Research License, or the Llama Community License
  depending on the model. See the wiki's Models page for the stocked
  options and their terms.
