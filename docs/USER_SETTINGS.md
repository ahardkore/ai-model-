# JSON settings in the dashboard menu

Everything the owner can change in Grove's JSON config files is manageable
from **Conversation settings** in the dashboard — no text editor required.
Two defaults changed with this panel:

- **Autonomy is on by default** under every profile (including
  `GROVE_PROFILE=pi5`/`laptop`). Stop it explicitly with
  `GROVE_IDLE_AUTONOMY=0`. A Pi Zero W still never runs idle jobs.
- **Web access is on by default** (`internet.enabled` in `settings.json`).
  Only an explicit `false` turns it off. Ordinary questions stay offline;
  only explicit requests (`/online`, research) go online.
- **File-backed context memory is on by default** (`icm.enabled` in
  `settings.json`, with `icm.budget_chars` = 1200 and `icm.keep_days` = 90). It files compact notes as
  plain markdown under the data folder and reads only the relevant leaves on
  each request; see [ICM_MEMORY.md](ICM_MEMORY.md). Set `icm.enabled` to
  `false` to stop both filing and retrieval.

## Where each file lives in the menu

| File | Settings-menu panel |
|---|---|
| `settings.json` | **JSON config files** (this page's panel) |
| `improvement.json` | **JSON config files** (this page's panel) |
| `commands.json` | **JSON config files** (this page's panel) |
| `grove-data/improvement/autonomy-settings.json` | **Autonomous idle work & goals** |
| `grove-data/chat-routing.json` | **Auto model selection** |

Generated state (ledgers, reports, job folders, inventories) and bundled
reference data are not editable settings and stay out of the menu.

## The JSON config files panel

Open **Conversation settings → JSON config files**, press **Load JSON
settings**, adjust, and **Save JSON settings**:

- **Switches and fields** for the headline keys: web access and search
  provider, the autonomous planner and its model, evidence workflow,
  checkpoints, retries, budgets, skill growth/suggestions, draft PRs,
  attempts/repetitions, speaker, Vosk model, camera labels and Ollama
  context. These write the same keys the files would contain by hand.
- **Raw JSON editors** for the full documents, covering everything else:
  `models`, `profiles`, `knowledge`, `aliases`, `intent_examples`,
  `voice_service`, improvement `tasks`/`routing_models`/`cluster`/
  `model_alternatives` and the tactic switches `adaptive_tactics`/`handoff`/
  `tool_growth` (see [feedback tactics, handoff and self-built tools](AUTONOMY.md#feedback-tactics-owner-handoff-and-self-built-tools)), spoken
  `commands`, and any future key. Unknown keys are preserved verbatim.

Safety rules, enforced by `user_settings.py` on the server:

- Every file is validated before any file is written (the improvement plan
  with the same `daily_improvement.validate_plan` the idle planner uses).
  An invalid document saves nothing.
- Each file carries a content-hash revision. If a file changed since you
  loaded it — another tab, a hand edit — the save is refused with a
  conflict message instead of overwriting the newer copy.
- Saves are atomic (temp file + fsync + replace). Symlinked config files
  are refused. Files are capped at 1 MiB.
- The panel is local-only: in shared preview it is disabled, like the
  other settings panels.

Settings saves apply immediately to chat and research (`settings.json` is
updated in the running dashboard; `improvement.json` is re-read by the idle
loop). The voice service reads `settings.json` when it starts, so voice
changes take effect on its next start. If a file is not valid JSON, Load
reports the error — fix that one line in the file by hand, then reload.
