"""Fixed, advisory self-maintenance skills for Grove's own state upkeep.

These guide the small advisory model during digest and pattern review; they
are never executable tools and never copied from state text or model output.
"""
import re

# Independently authored; ordered ties are stable. Guidance is selected from
# this catalog deterministically and is always advisory.
_SKILLS = {
    'maint-state-hygiene': ('State hygiene', 'Keep stored self-state short, current and deduplicated.', 'State hygiene: keep commitments, dispositions, threads and goals short, current and deduplicated; stale entries are reviewed or closed, not carried forever.', ('commitment', 'stale state', 'housekeeping', 'cleanup state', 'tidy')),
    'maint-coherence-check': ('Coherence checks', 'Surface contradictions between stored records.', 'Coherence: when new facts contradict stored dispositions or the life summary, surface the conflict instead of silently keeping both versions.', ('contradiction', 'conflict', 'coherence', 'inconsistent', 'conflicting memories')),
    'maint-episode-curation': ('Episode curation', 'Keep the episode log factual and dated.', 'Episodes: keep the bounded episode log factual and dated; summaries belong in digests, raw events in episodes, and neither is rewritten into the other.', ('episodes', 'episode log', 'history log', 'recorded events', 'journal')),
    'maint-digest-quality': ('Digest quality', 'Digests state changes without inventing commitments.', 'Digests: name what changed, what needs attention and what closed; a digest may summarise but must never invent new commitments or goals.', ('digest', 'summary quality', 'weekly summary', 'what changed')),
    'maint-rumination-guard': ('Rumination guard', 'Repeated concerns without new facts are deferred.', 'Anti-rumination: a repeated concern with no new facts is noted once and deferred, not re-litigated each pass; new evidence gates its re-entry.', ('rumination', 'looping concern', 'same worry again', 'repeated topic', 'stuck on')),
    'maint-goal-queue-hygiene': ('Goal queue hygiene', 'Few, dated goals with reopen conditions.', 'Goal queue: keep active goals few, dated and dispositioned; deferred goals carry a reopen condition, not only a postponement date.', ('goal queue', 'deferred goals', 'too many goals', 'goal backlog', 'queued goals')),
    'maint-pattern-evidence': ('Pattern evidence bar', 'Patterns need repeated outcomes, not single episodes.', 'Patterns: crystallise a disposition only from repeated outcomes (three or more), never from a single episode or a plausible-sounding summary.', ('pattern', 'recurring outcome', 'crystallised', 'repeated behaviour', 'trend in episodes')),
    'maint-provenance-labels': ('Provenance labels', 'Mark model-derived patterns as unverified.', 'Provenance: label model-derived patterns as model-derived and unverified so deterministic records stay distinguishable from advisory inferences.', ('provenance', 'model derived', 'unverified', 'source of pattern', 'who wrote this')),
    'maint-drive-balance': ('Drive balance review', 'Drives pinned at extremes signal stale evidence.', 'Drives: review drive energies against recent outcomes; a drive pinned at an extreme usually signals stale evidence, not a true priority.', ('drives', 'drive energy', 'priorities skewed', 'curiosity', 'coherence drive')),
    'maint-failure-triage': ('Failure triage', 'Group repeated failures by cause first.', 'Failures: group repeated failures by cause before proposing fixes; one-offs get notes, recurring causes get dispositions and repair proposals.', ('failures', 'repeated failure', 'triage', 'what keeps failing', 'error patterns')),
    'maint-repair-verification': ('Repair verification', 'Repairs count only after re-checking.', 'Repairs: count a self-repair done only after the diagnosed condition is re-checked; unapplied or unverified proposals stay proposals.', ('self repair', 'repair proposal', 'fix verification', 'apply fix', 'diagnose')),
    'maint-inbox-triage': ('Inbox triage', 'Unread notices are triaged promptly.', 'Inbox: triage unread items into act, note or dismiss promptly; a growing unread count is itself a state-health signal worth recording.', ('inbox', 'unread items', 'pending notices', 'triage inbox')),
    'maint-commitment-review': ('Commitment review', 'Honour, renegotiate or close commitments explicitly.', 'Commitments: review open ones regularly and honour, renegotiate or close them explicitly; silent expiry erodes trust in the whole state.', ('commitments', 'open promises', 'commitment review', 'outstanding commitments', 'promised')),
    'maint-context-budget': ('Context budget', 'Summarise old threads before the preamble fills.', 'Context budget: the self preamble is capped; when it fills, summarise old threads into the life summary instead of truncating mid-thought.', ('context budget', 'preamble length', 'context limit', 'carried history', 'life summary')),
    'maint-idempotence': ('Idempotent maintenance', 'Running consolidation twice equals running it once.', 'Idempotence: running consolidation twice must equal running it once; key maintenance on fingerprints so repeats change nothing.', ('idempotent', 'run twice', 'maintenance pass', 'consolidation', 'duplicate maintenance')),
    'maint-change-logging': ('Change logging', 'Material state changes recorded as dated episodes.', 'Change logging: record material state changes as dated episodes so later reviewers can tell what the system believed, and when.', ('change log', 'audit trail', 'what changed', 'state changes', 'record changes')),
    'maint-thread-closure': ('Thread closure', 'Close threads with an outcome disposition.', 'Threads: close threads with a disposition stating the outcome; open threads without reopen conditions are the main source of stale context.', ('threads', 'open thread', 'close thread', 'unfinished topic', 'thread hygiene')),
    'maint-goal-disposition': ('Goal dispositions', 'Ended goals record outcome and reason.', 'Dispositions: when a goal ends, record done, failed or abandoned with the reason; undated endings cannot be learned from later.', ('disposition', 'goal ended', 'abandoned goal', 'failed goal', 'closed goal')),
    'maint-privacy-boundaries': ('State privacy boundaries', 'No credentials or sensitive material in state.', 'Privacy in state: never store credentials or sensitive material in self-state; keep references and summaries, not private content itself.', ('privacy in state', 'credentials', 'sensitive data in memory', 'private material', 'secrets in state')),
    'maint-degradation-response': ('State degradation response', 'Quarantine damage and report degraded state.', 'Degradation: on load failure or partial parse, quarantine the damage, keep the backup path and report degraded; never improvise silently.', ('degraded state', 'corrupt state', 'state recovery', 'quarantine', 'backup state')),
    'maint-model-layer-limits': ('Model layer limits', 'The advisory model never creates commitments.', 'Model layers: the advisory summariser may digest and suggest patterns within caps; it never creates commitments, goals or repairs on its own authority.', ('subconscious model', 'summariser limits', 'model generated patterns', 'advisory only', 'small model')),
    'maint-review-cadence': ('Review cadence', 'Predictable rhythm, daily caps on novelty.', 'Cadence: maintain on a predictable rhythm with daily caps on new goals; bursts of novelty are queued, not absorbed all at once.', ('review cadence', 'maintenance schedule', 'daily cap', 'how often', 'consolidation rhythm')),
    'maint-duplicate-detection': ('Duplicate detection', 'Merge near-identical entries at review.', 'Duplicates: merge near-identical dispositions, threads or goals at review; duplicates inflate the apparent evidence for patterns.', ('duplicates', 'near identical entries', 'merge duplicates', 'dedupe', 'repeated entries')),
    'maint-owner-visibility': ('Owner visibility', 'Material self-state changes shown to the owner.', 'Visibility: summarise material self-state changes for the owner in Activity; maintenance never silently alters owner-visible commitments.', ('owner visibility', 'activity card', 'show changes', 'owner review', 'visible changes')),
}
_DEFAULTS = ('maint-state-hygiene', 'maint-coherence-check')


def catalog():
    """Return public descriptions, not model instructions or mutable data."""
    return [dict(id=key, title=value[0], description=value[1]) for key, value in _SKILLS.items()]


def _score(text, tokens, key, row):
    score = 0
    if key in text or row[0].casefold() in text:
        score += 5
    for term in row[3]:
        if ' ' in term:
            if term in text:
                score += 2
        elif (term in tokens or term + 's' in tokens or
              (term.endswith('y') and term[:-1] + 'ies' in tokens) or
              (term.endswith('s') and term[:-1] in tokens) or
              (len(term) >= 5 and (term + 'ing' in tokens or term[:-1] + 'ing' in tokens or
                                   term + 'ed' in tokens or term + 'd' in tokens))):
            score += 1
    return score


def select(context='', limit=3):
    """Choose up to three authored skills deterministically; state text is not output."""
    if not isinstance(context, str):
        context = ''
    text = ' '.join(re.findall(r'[^\W_]+', context[:6000].casefold(), re.UNICODE))
    tokens = set(text.split())
    ranked = []
    for index, (key, row) in enumerate(_SKILLS.items()):
        score = _score(text, tokens, key.replace('-', ' '), row)
        if score:
            ranked.append((score, index, key))
    chosen = [key for _score_value, _index, key in sorted(ranked, key=lambda r: (-r[0], r[1]))[:limit]]
    for key in _DEFAULTS:
        if len(chosen) >= limit:
            break
        if key not in chosen:
            chosen.append(key)
    return chosen


def contextual(context=''):
    """Bounded fixed guidance for a maintenance prompt; never state-derived instruction."""
    parts = [_SKILLS[key][2] for key in select(context)]
    return 'Grove self-maintenance skills (advisory): ' + ' '.join(parts)
