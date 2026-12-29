# Getting Started

## Install

Choose by platform. Release installers bundle every model Grove ships
and download nothing at install time, so setup works offline.

| Platform | Install |
| --- | --- |
| Windows | Run `GroveSetup-<version>.exe` from the `grove-v<version>` release |
| Raspberry Pi, 64-bit OS (Pi 4 / Pi 5) | Unpack the `grove-v<version>` release, then `sh install-pi.sh` |
| Raspberry Pi Zero W (original, 32-bit) | Unpack the `grove-zero-w-v<version>` release, then `sh install-zero-w.sh` |
| From a checkout (any platform) | `sh install.sh` — developer/maintenance path |

Useful installer options:

```sh
sh install-zero-w.sh --dry-run   # show the plan, change nothing
sh install-zero-w.sh --lan       # also serve on your network (no password — trusted networks only)
./install.sh --service           # systemd user service at login (from a checkout)
```

The Zero W edition is deliberately small: stdlib-only, its own build of
the native decoder, and the 17 models the board can actually load. It
installs by default on loopback only.

## First launch

From the Grove folder:

```sh
.venv/bin/python dashboard.py
```

Then open `http://127.0.0.1:8080` on that machine. Keep the dashboard on
loopback or a trusted network: in normal mode it has no login. The
opt-in `--preview` mode serves a disposable demo over HTTPS with a
token password — see
[Settings and Configuration](Settings-and-Configuration.md#preview-mode).

## A tour of the dashboard

- **Chat** — pick a model in the chat option list and talk. **Local
  tools** answers without a model (status, memory lookups, device
  actions). **Auto** lets Grove choose.
- **Read & learn** — add documents, extract answers from passages, and
  browse the reference collections.
- **Build** — create applications and code projects, inspect files, and
  run approved tests.
- **Activity** — cluster status, worker enrollment, background jobs.
- **Conversation settings** — model setup, knowledge, profiles, and the
  JSON config files (`settings.json`, `improvement.json`,
  `commands.json`). Almost everything configurable lives here; see
  [Settings and Configuration](Settings-and-Configuration.md).
- **Status pages** — hardware, load, resident models, worker health,
  and system-tuning results. `python grove_doctor.py` prints the same
  diagnostics from the terminal.

## First things to try

1. Send a chat message with **Local tools** to confirm the dashboard,
   then choose a bundled native model and ask how to make tea — small
   native models answer in a distinctive, literal style; that is
   expected.
2. Open **Read & learn** and install a reference collection (or
   **Download all collections**), then ask a question it can answer —
   Grove cites the source it used.
3. Add a PDF or text file as a document and ask about it.
4. Run `python grove_doctor.py` once and read the report; it explains
   smoothing for the current machine (context sizes, idle release).

## Next steps

- Multiple machines? [Workers and Clusters](Workers-and-Clusters.md).
- Drive space on another machine?
  [Storage and Data](Storage-and-Data.md).
- Bigger chat models? [Models and Training](Models-and-Training.md).
- Something not working? [Troubleshooting](Troubleshooting.md).
