# Grove packaging: installers and updates

> **Windows 1.0.3+ work in progress:** Do not install this branch over an
> existing copy yet. The Windows compatibility layer, coding workspace and background jobs are incomplete. Windows model setup
> has passed an automated live download and inference test, but the branch is
> still under development. The new Windows CI
> workflow builds an installer and checks startup, reinstall and uninstall
> data preservation; it has not been run for this branch. A passing smoke
> test would not establish full feature parity or validate a real Ollama
> download. Back up the existing installation and user data before any upgrade.


Status is marked for each part. "Tested here" means run in this Linux sandbox. Nothing below has been run on a real Raspberry Pi or on Windows.

## Parts

| Part | File | Status |
| --- | --- | --- |
| Release archive builder | `build_release.py` | Tested here. Builds `releases-build/grove-1.0.0.tar.gz` (287 files, 19.6 MB). |
| Updater (check, install with approval, roll back) | `../experiments-ai-model-patch/bench/grove_update.py`, `test_grove_update.py` | 14 unit tests pass. Full cycle tested over local HTTP: check, consent refused, install, rollback. |
| Raspberry Pi installer | `pi/install-pi.sh` | Tested here on x86 (`--force`): dry run, approval gate, real install into a scratch folder, and the update cycle. Not run on a Pi. |
| Windows installer | `windows/build-windows.ps1`, `windows/grove.iss`, `windows/Grove.cmd` | **Not built or run.** This sandbox has no Windows, Inno Setup or PowerShell. Build it on a Windows machine. |

## Release contents

The archive holds the code the app imports, found by following imports from `dashboard.py`, `voice_service.py` and `grove_update.py`. It includes the `bench/` modules the dashboard loads at run time, the static pages (`chat.html`, `dashboard.html`, `commands.json`), `packs/` and `releases/v0.11/`. Two of those were found by testing: `packs08` reads `packs/catalog.json` at import, and `teacher11` (imported by `assistant.py`) reads `releases/v0.11/coder.json` at import.

It does not include models, the book library, voice models, experiments, `settings.json` or any database. Those are user data.

A release-folder run was checked: `dashboard.py` starts and serves `chat.html` (HTTP 200) from the extracted release.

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

The script never runs apt and never starts services by itself. It writes the user units `~/.config/systemd/user/grove.service` (and `grove-voice.service` with `--voice`), backing up an existing unit first. To start Grove at boot without you logged in, run `loginctl enable-linger <user>` yourself. The script does not run this.

## Windows

On a Windows build machine with Inno Setup 6:

```
powershell -ExecutionPolicy Bypass -File windows\build-windows.ps1 -Archive grove-1.0.0.tar.gz -Version 1.0.0
```

This downloads the official embeddable Python 3.11 and the pinned packages, then writes `dist\GroveSetup-1.0.0.exe`. The installer is per-user (no administrator rights). The owner's `settings.json` is installed only if missing and is never removed by uninstall.

## Known gaps (need a decision or more work)

1. **Windows voice output.** `kokoro_voice` plays audio with `aplay`, which Windows does not have. Voice is off on Windows until a Windows audio path is added.
2. **Windows native engine.** `grove.cpp` is not built on Windows, so the Python engine is used.
3. **Windows updates.** Need a Windows link method (junctions and file links) before they are allowed.
4. **Chat hookup for updates.** Updates work from the command line. The natural-language "check for updates" / "install the update" path is not wired into the chat yet.
5. **Release hosting.** No update source is set. Choose where releases are published, then put that URL in `updates.manifest_url`.
6. **Product boundary.** The app pulls in about 180 modules, several of them experiments. The release includes all imported code. Narrowing it to a product list needs your decision.
7. **Source location.** The app source lives in `/tmp/ai-model-/`, outside the saved workspace. Only the copies in `ai-model-deliverables/` persist. Builds should run from a folder under the workspace.
