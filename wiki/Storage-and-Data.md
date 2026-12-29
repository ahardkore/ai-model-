# Storage and Data

Grove keeps everything it generates in one **data folder**: applications
it builds, the documents index, chat history, job folders, improvement
state, the cluster dispatch ledger, and tuning logs. The program folder
keeps only the code, models, shipped reference packs and the private
configuration files (`settings.json`, `improvement.json`,
`commands.json`, `cluster.json`).

## Choosing the data folder

**Conversation settings → JSON config files → Data folder** sets it
(restart required). Equivalent settings: `data_root` in `settings.json`,
or `GROVE_DATA_ROOT` in the environment. Precedence: `settings.json`
wins, then the environment variable, then the default `grove-data`
beside the program. Relative values resolve beside the program folder;
preview mode always uses `preview-data`.

The daily-improvement timer, system tuning and `grove_doctor.py` all
honor the same setting, so the whole installation moves as one.

## Central storage on one machine

A common layout: the data folder lives on a large hard drive in one
machine, mounted by the coordinator. Each machine then holds only the
program, its own models, and its small local state (worker job ledger,
pause files, test containers) — workers never mount the share.

1. Share the folder from the storage machine (NFS preferred).
2. Mount it on the coordinator, e.g. at `/mnt/grove-data`, and make the
   mount happen at boot **before** Grove starts.
3. Set **Data folder** to the mount path, restart Grove.

Caveats, plainly:

- **Exactly one coordinator per data folder.** Never point two
  dashboards at the same folder.
- **The mount must exist at startup.** If it does not, Grove creates a
  fresh local folder instead — automount with retry, or start the
  service only after the mount.
- **SQLite lives here.** Prefer NFS over SMB and a wired LAN.
- **Back up the drive** like any other single copy.

## What lives where

| Location | Contents |
| --- | --- |
| Program folder | Code, `models/`, shipped packs (read-only), `settings.json`, `improvement.json`, `commands.json`, `cluster.json` |
| Data folder | Chat history database, documents/knowledge/packs databases, applications, job folders, improvement state, cluster ledger, tuning log |
| Worker-local | Job ledger, pause/control files, code-test image — small and recreatable |

Existing installs keep databases that already sit beside the program
(`assistant.db`, `knowledge.db`, `packs.db`, and the cluster ledger under
`grove-data/improvement`) — upgrades never move history on their own.
New installs put them in the data folder from day one. Explicit
`index` / `packs_db` values in `settings.json` always win when set.

## Moving Grove to another machine

Grove does not migrate while running — a live dashboard holds open
SQLite files, listeners and in-flight jobs. The supported move is a
short, verified **cold handover**:

```sh
# Old main machine (dashboard stopped):
python grove_handover.py export ../grove-handover-bundle

# Copy the bundle across. Then, on the new machine:
python grove_handover.py verify ../grove-handover-bundle
python grove_handover.py restore ../grove-handover-bundle
python dashboard.py
```

The bundle contains the configuration files and a checksummed copy of
the data folder. Secret values in the settings `environment` section
are redacted in the bundle (re-enter them after the move), and the
cluster inventory is safe to carry because it stores token names, not
values. Restore refuses a non-empty target data folder or a bundle that
fails verification unless `--force` is passed, keeps replaced configs as
`<name>.pre-handover`, and clears the main-machine designation so the
new machine is main. Afterwards, enroll the old machine as a worker if
it stays in the cluster.

## Backups

A backup is the program folder's config files plus the data folder —
exactly what a handover bundle contains. Any file-level copy taken
while the dashboard is stopped is a valid backup; `grove_handover.py
export` gives you the same thing with checksums and secret redaction.
