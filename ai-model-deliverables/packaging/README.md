# Current installer builds (workflow default: 1.0.7)

Run the `build-installers` GitHub Actions workflow on the merged source; its default version is `1.0.7`. Choose a new semantic version when publishing a new build. It builds payloads directly from that checkout (not a stale committed archive), compiles the Windows executable on `windows-latest`, and installs/tests the Pi package on `ubuntu-24.04-arm`. Tested outputs and checksums are attached as workflow artifacts for 30 days. Build artifacts are not stored in Git; publishing them as GitHub Release assets is a separate explicit step. Dispatch `publish-installers` on `main` with the successful build run ID and matching version; it verifies both checksums and the Pi manifest, then publishes a single `grove-vVERSION` release with Windows and Pi assets. It refuses failed/non-main runs and source commits that are not ancestors of `main`.

The package includes split `web/` assets, explicit durable/worker/admin entry points, the default improvement policy, docs, geography data (`countries.json` and the atlas), evaluation and training samples, and static plus literal deferred runtime imports. It excludes owner settings, inventory credentials, databases and model weights. `file_locks.py` supplies actual cross-process exclusion on both platforms; the smoke test checks contention from a second process.

The workflow silently installs Windows into a temporary directory; the smoke test then checks startup, dashboard assets, settings/activity APIs, chat/history, geography and required runtime data. Linux/Pi also completes isolated indexing and embedding jobs and verifies that the evaluation worker runs without requiring a model. POSIX descriptor-inherited background supervisors, resource-limit workers, Linux managed Ollama, voice playback and automatic updates are **not Windows-supported**; packaging does not port those features. Calls requiring POSIX facilities may be refused/fail rather than running without their protections. The Windows native engine is not built; the Python engine is used.

The Pi installer retains `grove-data` across version upgrades, including owner goals and approvals. It installs Chromium system libraries through Playwright/apt (root or sudo required), but does not start services or activate deployment. Linux ARM64 CI is not a physical Raspberry Pi, real model, Docker workload or peripheral test. Installers need internet to fetch Python dependencies (Windows also fetches the embedded Python runtime).

Historical implementation notes follow; historical test counts and machine paths below are not current build results.

# Grove packaging: installers and updates

Status is marked for each part. "Tested here" means run in this Linux sandbox. Nothing below has been run on a real Raspberry Pi or on Windows.

## Parts

| Part | File | Status |
| --- | --- | --- |
| Release archive builder | `build_release.py` | Tested here. Builds `releases-build/grove-1.0.0.tar.gz` (287 files, 19.6 MB). |
| Updater (check, install with approval, roll back) | `../experiments-ai-model-patch/bench/grove_update.py`, `test_grove_update.py` | 14 unit tests pass. Full cycle tested over local HTTP: check, consent refused, install, rollback. |
| Raspberry Pi installer | `pi/install-pi.sh` | Tested here on x86 (`--force`): dry run, approval gate, real install into a scratch folder, and the update cycle. Not run on a Pi. |
| Windows installer | `windows/build-windows.ps1`, `windows/grove.iss`, `windows/Grove.cmd` | **Not built or run.** This sandbox has no Windows, Inno Setup or PowerShell. Build it on a Windows machine. |

## Release contents

The archive follows static and literal `DeferredModule` imports from `dashboard.py`, `voice_service.py`, `grove_update.py` and explicit CLI/worker entry points. It includes the `bench/` modules used at runtime, `dashboard.html`, `commands.json`, split `web/` assets, `docs/`, `packs/`, `releases/v0.11/` and `releases/v0.32/`. Required root data includes `countries.json`, `evaluation.jsonl`, `example.txt` and `conversations.jsonl`. The durable index, analysis, evaluation and chat-model workers are explicit entry points because `book_jobs.py` launches them by filename. `packs08` reads `packs/catalog.json`; `teacher11` reads `releases/v0.11/coder.json`; `geo32` reads `releases/v0.32/atlas.json`.

It does not include models, the owner's book library, voice models, experiments, `settings.json`, `cluster.json` or databases. It includes the credential-free `cluster.example.json` template. The tracked `conversations.jsonl` is a sample; Pi seeds it only when owner data is absent, and Windows installs it only if missing, preserving owner overrides. Pi links the owner inventory to `data/cluster.json` and migrates a real inventory from an older active release without overwriting existing owner data; Windows leaves owner inventory in `app/` untouched.

The dashboard serves `dashboard.html` at `/` (HTTP 200); there is no separate `chat.html`. `smoke_release.py` checks that page and its assets, real chat/history requests and, on Linux, isolated durable jobs. Run it against an installed/extracted app with an owner settings file: `python ai-model-deliverables/packaging/smoke_release.py --app /path/to/app --python /path/to/python`.

## Updates

- Code goes in `versions/<version>/`. `current` points at the active one. User data lives in `data/` and is linked into each version, so an update changes code only.
- Every update needs its own approval. Nothing downloads or installs unless the owner approves the exact version the manifest offers (`install --approve VERSION`). Approving one version does not approve the next, and there is no standing or automatic install.
- The manifest URL is set in `settings.json` under `updates.manifest_url`. It is empty by default, so no update source is contacted until you set one.
- Downloads must be https. The archive's size and SHA-256 must match the manifest before anything is extracted. The archive is checked for absolute paths, `..`, and links.
- Rollback switches back to the previous version. Every check, install and rollback is logged to `updates/updates.log`.
- Updates are **not supported on Windows yet**. The updater refuses there.

Command line (from the install root):

```
python3 current/grove_update.py status --root ~/grove
python3 current/grove_update.py check --root ~/grove
python3 current/grove_update.py install --root ~/grove --approve VERSION
python3 current/grove_update.py rollback --root ~/grove
```

## Raspberry Pi

```
sh install-pi.sh --archive grove-1.0.0.tar.gz --dry-run      # show the plan, change nothing
sh install-pi.sh --archive grove-1.0.0.tar.gz --voice        # asks for "yes" first
systemctl --user enable --now grove.service
```

The script automatically runs Playwright’s Chromium setup, including apt system libraries, and verifies OCR/browser readiness before switching the active version. Run as the intended Grove user with sudo available for library installation, so the browser cache and user units belong to that user. It never starts services by itself. It writes the user units `~/.config/systemd/user/grove.service` (and `grove-voice.service` with `--voice`), backing up an existing unit first. To start Grove at boot without you logged in, run `loginctl enable-linger <user>` yourself. The script does not run this.

## Windows

On a Windows build machine with Inno Setup 6:

```
powershell -ExecutionPolicy Bypass -File windows\build-windows.ps1 -Archive grove-1.0.0.tar.gz -Version 1.0.0
```

This downloads the official embeddable Python 3.11, the shared `requirements.txt` (including OCR models), and Chromium, verifies OCR/browser startup, then writes `dist\GroveSetup-1.0.0.exe`. The installer is per-user (no administrator rights). The owner's `settings.json` is installed only if missing and is never removed by uninstall.

The installer adds four shortcuts: **Grove** (dashboard in the default browser), **Grove app** (dashboard in its own Edge/Chrome `--app` window with a clean Grove-only profile — no tabs or extensions; falls back to the default browser if neither is installed), **Grove (low power)** (the `laptop` resource profile), and **Grove doctor** (the resource report). Setting `GROVE_APP=1` in `grove-local.cmd` makes any of them use the app window. The Windows installer also bundles a Qwen3-0.6B GGUF model with the llama.cpp runtime, so a real chat model runs locally with no Ollama installed; the bundled `Native` models need neither (tiny toy models, useful offline/smoke checks rather than general chat).

## Known gaps (need a decision or more work)

1. **Windows voice output.** `kokoro_voice` plays audio with `aplay`, which Windows does not have. Voice is off on Windows until a Windows audio path is added.
2. **Windows native engine.** `grove.cpp` is not built on Windows, so the Python engine is used.
3. **Windows updates.** Need a Windows link method (junctions and file links) before they are allowed.
4. **Chat hookup for updates.** Updates work from the command line. The natural-language "check for updates" / "install the update" path is not wired into the chat yet.
5. **Release hosting.** No update source is set. Choose where releases are published, then put that URL in `updates.manifest_url`.
6. **Product boundary.** The release follows runtime imports and explicit entry points; it is not a separately curated product module list.
7. **Source location.** Run the builder from the repository checkout, not from an extracted or historical release. The workflow passes `--source .`; local builds can use the checkout path explicitly.


## Automatic research runtime setup

Windows builds now include Chromium in the installer’s `browsers/` directory.
The launcher selects that installed directory, so no first-use browser download,
Node/npm installation or search key is needed. The builder downloads the browser
and checks OCR models/browser launch before compiling the EXE. The Pi installer
installs all shared runtime requirements, Chromium and system libraries before
activating the release. Both paths fail explicitly if setup/readiness fails.
Existing owner settings and the `internet.enabled` choice are preserved; the
default search adapter needs no account. Browser provisioning is not deployment
of any generated application. This increases installer size/downloads and Pi
system dependencies. Builds still require Windows/ARM64 CI validation; the current
sandbox has not produced or published updated platform installers.

## Installer recovery, preflight and logs (1.0.5+ source)

- Pi dependencies and Chromium now live in each release's `.venv` and `.browsers`
  directories. The active symlink switches only after setup/readiness and service
  file preparation succeed. Failed setup leaves the old runtime intact; failed
  service preparation restores prior units. Same-version overwrites are refused.
  Start the installed interpreter as `~/grove/current/.venv/bin/python`, not the
  legacy shared `~/grove/.venv/bin/python`. Old runtimes are retained. To roll back,
  stop Grove, atomically repoint `current` to the previous version, and restart.
  System apt library changes are shared OS changes and are **not** rolled back.
- Pi checks Python/architecture, apt/sudo authorization, writable install parent,
  4 GiB free space, safe archive members and download-host DNS. Dry run prints the
  plan without downloading/installing/checking sudo. Run `sudo -v` first if the
  user has no cached sudo authorization. Logs: `HOME/install-logs/install-*.log`.
- Windows builds check x64 Windows, version, tools, disk space and download-host
  DNS before replacing staging. Build logs: `windows/dist/build-*.log`. Installed
  upgrades snapshot `app`, `python`, `browsers` and `Grove.cmd` under `.rollback/`.
  A failed readiness check attempts runtime restoration; a failed restore keeps
  the complete snapshot. Keep Grove stopped during install/restore: this is not a
  live database snapshot. Installer metadata/registry and abrupt power loss are
  not transactional. Install logs: `%LOCALAPPDATA%\Grove\install-logs` (plus Inno's
  `/LOG=...` for setup-engine failures). Backup requires its size plus 4 GiB free.
- Existing owner data is included in the Windows snapshot. Do not run an old
  snapshot over newer owner data without a separate current backup. For recovery,
  run the snapshot's Python with `installer-support/install_transaction.py restore
  INSTALL_ROOT SNAPSHOT_PATH`. Snapshots are deliberately retained for inspection;
  remove old ones yourself only after verifying the install.
- DNS preflight is not a successful-download guarantee; pip/Playwright still check
  actual TLS/downloads. The CI jobs build/install, test real scanned-PDF OCR and
  browser JavaScript, exercise a Windows reinstall/owner-data sentinel, and reject
  an active Pi version overwrite. Windows CI is not proof of every non-admin
  machine configuration; Linux ARM64 CI is not a physical Pi hardware test.


First platform pass: Windows built, installed, exercised scanned-PDF OCR/browser
JavaScript, and passed a reinstall/owner-data test. Ubuntu ARM64 initially refused
Chromium's user-namespace sandbox. The installer failed before activation. The CI
runner now permits those namespaces on its ephemeral VM only; production setup
does not weaken sandboxing. AppArmor-restricted hosts receive an early preflight
error requiring administrator browser-profile/namespace configuration.

For isolated-runtime installs, use `install-pi.sh` for future upgrades as well.
The older code-only updater now refuses to activate a release with no prepared
runtime rather than breaking the service's interpreter path. It can still
check available versions; install/rollback to unprepared versions requires the
installer/manual runtime preparation. Logs are uploaded even on CI failure.
