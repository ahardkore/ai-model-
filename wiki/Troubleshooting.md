# Troubleshooting

Start with the doctor — it reports the effective settings (including
when `settings.json` is winning over the launch environment), the
resolved data folder, host sensing and recommendations:

```sh
python grove_doctor.py
```

Then match your symptom below.

## Dashboard problems

- **Page does not load.** The dashboard listens on port 8080 (push
  events on 8081, changeable via `GROVE_EVENTS_PORT`). Check the
  service/process is running (`systemctl --user status grove` for
  service installs) and that you opened the machine the dashboard runs
  on. In normal mode there is no login — loopback or trusted network
  only.
- **"Settings saved but nothing changed."** Some App settings take
  effect only at startup and are labelled **restart** in the panel.
  Restart the dashboard. The data folder is one of them.
- **A settings save was rejected.** Validation protects the file: the
  panel shows the reason and the file is untouched. If you edited the
  JSON by hand meanwhile, saves are revision-checked — reload the panel
  rather than forcing.

## Chat model problems

- **Model missing from the list.** Native models are discovered from
  `models/` at startup (restart after adding files). Ollama models
  register only after Ollama reports a successful install — check
  Ollama is running (`ollama list`) and re-run the dashboard installer
  for the model.
- **`cluster:<tag>` never answers.** The worker must be started with
  that exact tag in its `--model` list, be reachable at the inventory
  URL, and share the token value named by `token_env`. No ready worker
  advertising the tag means no local fallback — by design. Common cause
  on small boards: the profile refuses the model kind (a Pi Zero W will
  never serve GGUF/Ollama tags) and says so in its reply/status.
- **Model refused as too big.** Published minimum RAM exceeds host
  memory; the refusal happens before dispatch. Choose a smaller
  quantization/tag.
- **Slow or swapped.** Context caps and idle release are tuned per
  profile; check the doctor's recommendations, and consider
  `GROVE_MODEL_IDLE_SECONDS` / `GROVE_INFERENCE_THREADS` in App
  settings. Boards without an AI accelerator get smaller Ollama
  contexts by design.

## Cluster problems

- **Worker offline in the inventory.** The inventory is read, not
  probed — offline workers still list. Check the worker machine:
  service running, hostname resolvable, TLS port (8091 by default)
  reachable, token env var set to the same value on both sides.
- **Wrong worker answers.** Duplicate tags dispatch to the ready
  worker with most free memory. Remove the tag from the other worker's
  `--model` list to steer deterministically.
- **Main-machine dropdown shows a stale entry.** A designated machine
  that left the inventory is preserved and labelled
  `(main, not enrolled here)` so a migration is never silently lost.
  Choose **This machine** to clear the designation.

## Storage surprises

- **Grove created a new local `grove-data` folder.** Usually the mount
  was absent at startup. Fix the automount/boot order, then check with
  `grove_doctor.py` which data root is in effect.
- **Two dashboards, one data folder.** Never do this — corruption risk.
  One coordinator per data folder, always.
- **Handover bundle fails verification.** Re-copy the bundle (media
  errors are common) and verify again; `--force` exists for accepting
  damaged bundles knowingly, not as a first resort. Remember `.lock`
  files and rollback snapshots are excluded by design.

## REA problems

- **Enable REA fails.** The panel shows REA's own error verbatim. The
  usual cause is a Node.js older than REA 7.1.0's floor (≥ 22.23.4 /
  24.22.1+ / 26.12.1+). Nothing is saved on failure.
- **REA stays off despite `GROVE_REA_CLI`.** A saved "off" in the admin
  switch deliberately blocks the environment fallback. Toggle the
  switch to re-enable.

## Preview mode

- **Cannot sign in.** Preview needs HTTPS and the password from
  `GROVE_PREVIEW_TOKEN` (App setting or environment); sign in as user
  `grove`. A token in plain HTTP is a credential leak — keep the
  HTTPS setup intact.

## Still stuck?

Collect: `python grove_doctor.py` output, the dashboard status page,
and (for service installs) `journalctl --user -u grove`. The inventory
file `cluster.json` is safe to share (token names only); `settings.json`
is **not** (it may hold secrets).
