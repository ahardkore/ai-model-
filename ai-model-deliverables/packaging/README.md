# Grove packaging: installers and updates

Status is marked for each part. "Tested here" means run in this Linux sandbox. The Pi installer has not been tested on physical Pi hardware; the Windows installer is smoke-tested on a hosted Windows CI runner, not a user's desktop.

## Parts

| Part | File | Status |
| --- | --- | --- |
| Release archive builder | `build_release.py` | Tested here. Builds `releases-build/grove-1.0.2.tar.gz` (292 files, 19.7 MB). Includes the dashboard's runtime bench modules (`RUNTIME_BENCH`) and static data trees required by imported code. |
| Updater (check, install with approval, roll back) | `../experiments-ai-model-patch/bench/grove_update.py`, `test_grove_update.py` | 14 unit tests pass. Full cycle tested over local HTTP: check, consent refused, install, rollback. |
| Raspberry Pi installer | `pi/install-pi.sh` | Tested here on x86 (`--force`): dry run, approved install, native engine build (g++), and `/status` JSON, `dashboard.html` (HTTP 200) and `grove_update.py status` from the installed tree. Not run on a Pi. |
| Windows installer | `windows/build-windows.ps1`, `windows/grove.iss`, `windows/Grove.cmd` | Built on a real Windows runner (`windows-latest`) by `.github/workflows/build-installers.yml`, then smoke-tested with a silent install: `/status` returns JSON and `/` serves `dashboard.html` over HTTP 200. Not run on a desktop Windows machine. |

## Releases

Both installer releases are published on GitHub Releases:

- **`windows-installer-v1.0.2`** — `GroveSetup-1.0.2.exe` (per-user installer) and its SHA-256.
- **`pi-installer-v1.0.2`** — `grove-1.0.2.tar.gz`, `install-pi.sh`, `grove-1.0.2.manifest.json`.

The 1.0.2 release also includes the runtime country atlas at `releases/v0.32/atlas.json`, used by geography lookups. On Windows, the dashboard handles platforms without `os.getloadavg()` by returning an unavailable load value instead of failing `/status`; the hardware panel labels unavailable memory/load measurements rather than rendering `NaN`.

The manifest's `url` points at the Pi release asset, so the updater is ready to use once you
copy that manifest to a stable URL and put it in `settings.json` under `updates.manifest_url`.

## Release contents

The archive holds the code the app imports, found by following imports from `dashboard.py`, `voice_service.py` and `grove_update.py`. It includes the `bench/` modules the dashboard loads at run time, the static pages (`chat.html`, `dashboard.html`, `commands.json`), `packs/`, `releases/v0.11/` and `releases/v0.32/`. `packs08` reads `packs/catalog.json`, `teacher11` (imported by `assistant.py`) reads `releases/v0.11/coder.json`, and `geo32.py` plus `accuracy22.py` need the country atlas and evaluation data from `releases/v0.32/`.

It does not include models, the book library, voice models, experiments, `settings.json` or any database. Those are user data.

A release-folder run was checked: `dashboard.py` starts and serves `dashboard.html` (HTTP 200) from the extracted release.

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
sh install-pi.sh --archive grove-1.0.2.tar.gz --dry-run      # show the plan, change nothing
sh install-pi.sh --archive grove-1.0.2.tar.gz --voice        # asks for "yes" first
systemctl --user enable --now grove.service
```

The script never runs apt and never starts services by itself. It writes the user units `~/.config/systemd/user/grove.service` (and `grove-voice.service` with `--voice`), backing up an existing unit first. To start Grove at boot without you logged in, run `loginctl enable-linger <user>` yourself. The script does not run this.

## Windows

On a Windows build machine with Inno Setup 6:

```
powershell -ExecutionPolicy Bypass -File windows\build-windows.ps1 -Archive grove-1.0.2.tar.gz -Version 1.0.2
```

This downloads the official embeddable Python 3.11 and the pinned packages, then writes `dist\GroveSetup-1.0.2.exe`. The installer is per-user (no administrator rights). The owner's `settings.json` is installed only if missing and is never removed by uninstall.

The same build runs in CI on `windows-latest` (`.github/workflows/build-installers.yml`), which also smoke-tests the installer and publishes `GroveSetup-1.0.2.exe` to the `windows-installer-v1.0.2` release.

## Known gaps (need a decision or more work)

1. **Windows voice output.** `kokoro_voice` plays audio with `aplay`, which Windows does not have. Voice is off on Windows until a Windows audio path is added.
2. **Windows native engine.** `grove.cpp` is not built on Windows, so the Python engine is used.
3. **Windows updates.** Need a Windows link method (junctions and file links) before they are allowed.
4. **Chat hookup for updates.** Updates work from the command line. The natural-language "check for updates" / "install the update" path is not wired into the chat yet.
5. **Release hosting.** Releases are now published on GitHub Releases (`windows-installer-v1.0.2`, `pi-installer-v1.0.2`) and `grove-1.0.2.manifest.json` carries the release asset URL. Owners who want updates put that manifest on a stable URL and set `updates.manifest_url` in `settings.json`.
6. **Product boundary.** The app pulls in about 180 modules, several of them experiments. The release includes all imported code. Narrowing it to a product list needs your decision.
7. **Source location.** The app source lives in `/tmp/ai-model-/`, outside the saved workspace. Only the copies in `ai-model-deliverables/` persist. Builds should run from a folder under the workspace. (The 1.0.2 rebuild assembled the build source under the workspace from the repo tree plus the deliverables bench overlay.)
