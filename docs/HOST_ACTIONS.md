# Boot autostart and owner-run host actions

## Start Grove automatically when the Pi boots

`./install.sh --service` installs a per-user systemd unit
(`~/.config/systemd/user/grove.service`) and starts it now. A per-user
service only starts at boot when **lingering** is enabled for your user;
without it the Pi boots to a stopped Grove and nothing looks broken —
Grove simply is not running. The installer now enables linger for you
(one `sudo loginctl enable-linger "$USER"` prompt during install) and
tells you plainly if it could not.

Verify any time:

```sh
loginctl show-user "$USER" -p Linger        # Linger=yes means boot start works
systemctl --user status grove.service
```

Or check in one command (see below): `python3 autonomy_admin.py host status`
reports `service_mode` (`user`/`system`/null) and `service_state`.

Notes:

- The daily-improvement timer (`grove-improvement.timer`, written by
  `daily_improvement.py`) is also a per-user unit and needs the same
  linger setting.
- The dashboard binds `127.0.0.1` by default. To reach it from the LAN,
  set `GROVE_BIND_HOST` and `GROVE_ALLOWED_HOSTS` under **App settings →
  environment** in the dashboard itself; no unit-file editing is needed
  and the values apply at next start.
- Prefer a system unit instead? Copy the generated user unit to a system
  unit with `User=` set to your account and `sudo systemctl enable --now
  grove.service`. `host restart` detects either form; restarting a
  system unit from the CLI needs your `sudo`, which the tool never types
  for you — it prints the exact command.

## Owner-run host commands

From the Grove checkout, in your own terminal:

```sh
python3 autonomy_admin.py host status    # service mode/state, RAM, disk, git head
python3 autonomy_admin.py host restart   # restart the grove.service unit
python3 autonomy_admin.py host update    # git pull --ff-only, then restart
```

`update` refuses to run on a dirty working tree (commit or stash first)
and only ever fast-forwards. `status` is read-only and also reports
`/proc/meminfo` totals — Grove does not drop OS caches or otherwise
"free RAM" on its own; that needs root and gains little on a Pi.

## Why the model cannot run these itself

By design, nothing in Grove grants the chat/autonomy model a shell:

- Commands are a fixed allowlist executed as argv lists with no shell
  (`host_actions.py`); there is no free-form input to inject into.
- The coding workspace is confined to one owner-chosen directory
  (`GROVE_PROJECT_ROOT`): relative paths only, no parent/hidden segments,
  no symlink following, regular UTF-8 files up to 128 KiB.
- Candidate code is tested only inside the pinned Docker runner
  (`--network=none`, read-only snapshot); risky changes stop for owner
  review, and merges/deploys stay manual.
- REA inspection (207 gated commands) sits behind owner switches plus a
  recorded acknowledgment, and installer-class operations additionally
  need per-invocation owner confirmation.

Host files, web pages and model output are all treated as untrusted
data. A model that could award itself a shell would turn any prompt
injection in that data into full host compromise, so these actions stay
in the owner's hands.
