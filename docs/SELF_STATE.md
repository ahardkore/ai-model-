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
attention pressure — into threads, dispositions and episodes. The
deterministic core makes no model calls; idempotent by key. The idle scheduler runs it throttled (every
6 h) from its tick when idle; the dashboard **Consolidate now** button
forces a pass.

## Background summarizer (optional small model)

`subconscious.py` adds one advisory layer on top of consolidation: an
installed ~1B abliterated chat model (Qwen2.5 1.5B or Llama 3.2 1B)
reads a bounded fact bundle — open threads, dispositions, active goals,
recent episodes, unread inbox titles, latest experiment — and writes a
short digest. It lands as a dated episode (`digest-YYYY-MM-DD`) and one
keyed inbox item. It **never** creates commitments, goals, dispositions
or threads, and the deterministic pass is unchanged when the layer is
off, unconfigured, short of RAM, or the model errors (every outcome is
recorded as a status in self-state meta and shown in Activity).

Resolution order: `GROVE_SUBCONSCIOUS=off` disables the layer;
`GROVE_SUBCONSCIOUS_MODEL` (tag or `ollama:tag`) wins next; then the
Activity → Grove self-state dropdown choice; then the first installed
candidate in `chat-model.json` (Qwen2.5 1.5B abliterated before Llama
3.2 1B). Install one under Conversation settings → *Install a chat
model* and it becomes the summarizer automatically. A fingerprint of
the fact bundle is stored after each successful digest, so unchanged
facts never re-run the model; prior digests are excluded from the
inputs, so it never summarizes itself. The catalog RAM floor must fit
free RAM (Hailo-served models skip the host test, as in chat), output
is capped at 160 tokens, and prompts treat all facts as data.

## Drives, crystallisation and coherence

Three more mechanisms borrowed from Molly's Agency/Memory/Recovery:

**Drives** (`drives.py`) — four persistent energies in `[0, 1]` kept in
self-state meta: *care* (health pressure), *completion* (open loops),
*curiosity* (accumulated signals) and *coherence* (order; depressed
while repairs are outstanding). Consolidation moves each energy toward
a signal-derived target; between updates they decay to the 0.5
baseline with a 7-day half-life. Drives modulate the goal queue
transparently: generated priorities scale with the matching drive, and
*curiosity* goals are only generated above a curiosity threshold —
health and unfinished goals are always generated. Owner dispositions
nudge completion/coherence. Energies are shown in Activity.

**Crystallisation** — during consolidation, outcome states that repeat
in recent history (≥3 runs, excluding failures, which already have
reason-keyed dispositions) crystallise into pattern dispositions
(`pattern:<state>`, hit-counted, idempotent). Consolidation also
maintains `meta.life_summary`: a one-line autobiographical tally
(episode outcomes, commitment outcomes, open threads/goals) injected
into the frozen chat context as "Carried history:".

Model-driven crystallisation (`subconscious.crystallise`) complements
this: when a small summarizer model is configured, it reads episodes,
existing dispositions, threads, inbox titles and the life summary and
may propose at most two recurring patterns per pass. Accepted patterns
are stored as `pattern-model:*` dispositions prefixed "Model-
crystallised pattern (small-model review, unverified): …" — provenance
travels with the text into chat — deduped against existing
dispositions and by input fingerprint (model outputs are excluded
from the fingerprint, so a successful pass never immediately
re-runs), and capped at six model patterns in total. Deterministic
patterns are unchanged; with no model configured the pass reports
`not_configured`.

**Coherence / re-coherence** (`self_repair.coherence_report`) — a
read-only continuity check (new / coherent / degraded, with issues and
carried counts) shown in Activity. Applying a self-repair now also
records a dated `recovery-YYYY-MM-DD` episode ("Re-cohered after
self-repair … N commitments, M threads carried forward"), so a
recovery becomes part of the carried history rather than a silent
file swap.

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
- `GROVE_SUBCONSCIOUS=off` — disables only the small-model digest;
  `GROVE_SUBCONSCIOUS_MODEL=<tag>` picks the summarizer explicitly.
- Activity → **Grove self-state** card shows commitments, goals with
  Done/Defer/Dismiss, repair proposals with Apply, and lets you record
  commitments or force consolidation.
