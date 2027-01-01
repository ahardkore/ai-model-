# Grove self-state: continuity across sessions

Grove persists files and history, but until now every chat started as a
stranger. The **self-state** layer gives Grove a carried self: a small,
bounded, persistent sense of identity, commitments, open threads and
learned dispositions that survives restarts — and, via backup/quarantine
recovery, even corrupt state files.

## Where it lives

`<data-root>/improvement/self.json` (beside `idle-scheduler.json` and
`inbox.json`), written atomically with mode `0600`. The last-good copy is kept
at `self.json.bak`. If the primary is unreadable, loads recover from the
backup; if both are unreadable they are quarantined as
`self.json.corrupt-<stamp>` and a fresh default state is seeded, so the
system re-coheres instead of failing. See `self_repair.py` for the
owner-approved repair proposals built on the same probes.

Contents (all capped): `identity` (frozen self-context, ≤2400 chars),
`commitments` (open promises: kept/broken/released), `dispositions`
(learned tendencies with hit counts), `threads` (open loops),
`goals` (the intrinsic queue below), `episodes` (one-line outcome
history), and `meta` (maintenance stamps, goal habituation counts).

## Carry-forward into chat

`self_state.chat_preamble()` renders a bounded (≤4000 chars) block —
identity, open commitments, top dispositions, open threads, recent
episodes — and `Assistant._ask` injects it into the chat policy.
Writing/code-drafting prompts are deliberately *not* given the preamble:
continuity is for conversation, not for file-editing contracts.

An honest note on "KV carry-forward": Grove's runtimes (Ollama,
llama.cpp, LAMQ) do not expose portable KV-cache tensors across
processes, so continuity rides on this injected context rather than raw
cache state. Within a running server, keep-alive (5m in the tight tier)
already preserves the live KV between turns.

## Consolidation ("dreaming")

`consolidation.py` deterministically distills bounded signals — latest
experiment report, recent history summaries, scheduler state, inbox
attention pressure — into threads, dispositions and episodes. No model
calls; idempotent by key. The idle scheduler runs it throttled (every
6 h) from its tick when idle; the dashboard **Consolidate now** button
forces a pass.

## Intrinsic goal queue

`intrinsic_goals.py` maintains self-generated goals in three kinds:
**health** (payload incomplete, runner missing — auto-resolved when the
condition clears), **unfinished** (experiments awaiting your review —
never auto-dropped), and **curiosity** (bounded look-ins: accumulated
attention, repeated failure patterns; at most one queued).

Anti-rumination is structural: ≤12 active goals, ≤4 new per day, 24 h
cooldown after a deferral, health/curiosity goals dropped after 2
deferrals, and any goal *key* regenerated 3 times over its life is
retired (habituation). The owner disposes goals (Done / Defer /
Dismiss) in Activity → Grove self-state; the queue executes nothing by
itself. New goals also post to the dashboard inbox once.

## Self-repair proposals

`self_repair.diagnose()` probes the state files and proposes fixes:
restore self-state from `.bak`, quarantine-and-reset corrupt
self/scheduler/inbox state, or manual-fix guidance for an incomplete
Grove folder. **Apply** is always an explicit dashboard action; the fix
quarantines rather than deletes, records a disposition ("Self-repair
applied: …") and posts to the inbox — the repair becomes part of the
carried history.

## Controls

- `GROVE_SELF_STATE=off` — disables the layer (no injection, no
  maintenance, dashboard actions refuse).
- Activity → **Grove self-state** card shows commitments, goals with
  Done/Defer/Dismiss, repair proposals with Apply, and lets you record
  commitments or force consolidation.
