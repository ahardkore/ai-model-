"""Live self-audit over Grove's real record files (278/282, live form).

The tranche-12 self-model tools (``self_model.calibrate`` etc.)
analyze caller-supplied hypothetical records. This engine applies the
same instruments to the records Grove actually writes:

- ``settings_changes``: drift/oscillation analysis of
  ``settings_changes.log`` (JSONL ``{time, change, values}`` written by
  the settings panels) — which settings change, how often, and which
  flip back and forth.
- ``audit_chain``: verifies a hash-chained audit-trail JSONL file
  (``audit_trail`` format, used by the credential vault, quarantine
  downloads and replication bundles) and summarizes its events.
- ``calibration_file``: reads recorded ``{confidence|probability,
  outcome}`` JSONL predictions and runs them through
  ``self_model.calibrate`` so calibration reflects Grove's recorded
  forecasts rather than a supplied sample.

All operations are read-only. Files are opened with ``O_NOFOLLOW``
under a size cap and must resolve inside the workspace root (the
current directory, or an explicit ``root`` in the spec); a missing
file yields an ``exists: False`` report instead of an error. Inline
``lines``/``records`` may be supplied instead of a path — useful for
the dashboard and for tests. Nothing here writes to any record file.
"""
import json
import math
import os
from collections import Counter
from pathlib import Path

import audit_trail
import self_model

MAX_BYTES = 8 * 1024 * 1024
MAX_LINES = 100000
MAX_LINE_CHARS = 100000


def _inline_lines(spec):
    lines = spec.get('lines')
    if lines is None:
        return None
    if not isinstance(lines, list) or len(lines) > MAX_LINES \
            or not all(isinstance(line, str) and len(line) <= MAX_LINE_CHARS
                       for line in lines):
        raise ValueError('lines must list at most %d short strings.' % MAX_LINES)
    return lines


def _read_lines(spec, default_path=None):
    """Return (lines, label, exists). Inline lines always exist."""
    inline = _inline_lines(spec)
    if inline is not None:
        return inline, 'inline', True
    rel = spec.get('path') or default_path
    if not isinstance(rel, str) or not rel.strip() or len(rel) > 500:
        raise ValueError('path must be a short workspace-relative file path.')
    root_value = spec.get('root')
    root = Path(root_value).resolve() if isinstance(root_value, str) \
        and root_value.strip() else Path.cwd().resolve()
    if not root.is_dir():
        raise ValueError('root must be an existing directory.')
    candidate = (root / rel).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError('path must stay inside the workspace root.')
    if not candidate.is_file():
        return None, rel, False
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(candidate, flags)
    try:
        if os.fstat(fd).st_size > MAX_BYTES:
            raise ValueError('record file exceeds the %d-byte cap.' % MAX_BYTES)
        chunks = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(fd)
    text = b''.join(chunks).decode('utf8', 'replace')
    lines = text.splitlines()
    if len(lines) > MAX_LINES:
        raise ValueError('record file exceeds the %d-line cap.' % MAX_LINES)
    return lines, rel, True


def _parse_jsonl(lines):
    records = []
    malformed = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            malformed += 1
            continue
        if not isinstance(value, dict):
            malformed += 1
            continue
        records.append(value)
    return records, malformed


def _flatten(values):
    flat = {}
    if not isinstance(values, dict):
        return flat
    for key, value in values.items():
        if isinstance(value, dict):
            for sub_key, sub_value in value.items():
                flat['%s.%s' % (key, sub_key)] = sub_value
        else:
            flat[key] = value
    return flat


def _canonical(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        return repr(value)[:200]


def settings_changes(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    lines, label, exists = _read_lines(spec, 'settings_changes.log')
    base = dict(operation='live/settings_changes', path=label, exists=exists,
                entries=0, malformed_lines=0, timespan_seconds=None,
                keys_changed=0, most_changed=[], oscillations=[],
                distinct_change_summaries=0,
                note='Drift/oscillation over recorded settings saves; '
                     'an oscillating key is changed back to a previous '
                     'value, which usually signals an unsettled default.')
    if not exists:
        return base
    records, malformed = _parse_jsonl(lines)
    base['entries'] = len(records)
    base['malformed_lines'] = malformed
    times = [r['time'] for r in records
             if isinstance(r.get('time'), (int, float))
             and not isinstance(r.get('time'), bool)]
    if len(times) >= 2:
        base['timespan_seconds'] = max(times) - min(times)
    per_key = Counter()
    sequences = {}
    summaries = Counter()
    for record in records:
        summary = record.get('change')
        if isinstance(summary, str) and summary.strip():
            summaries[summary.strip()[:200]] += 1
        for key, value in _flatten(record.get('values') or {}).items():
            per_key[key] += 1
            sequences.setdefault(key, []).append(_canonical(value))
    base['keys_changed'] = len(per_key)
    base['most_changed'] = [[k, c] for k, c in per_key.most_common(10)]
    base['distinct_change_summaries'] = len(summaries)
    oscillations = []
    for key, sequence in sequences.items():
        flip_backs = sum(1 for i in range(2, len(sequence))
                         if sequence[i] == sequence[i - 2]
                         and sequence[i] != sequence[i - 1])
        if flip_backs:
            oscillations.append(dict(key=key, flip_backs=flip_backs))
    base['oscillations'] = sorted(oscillations,
                                  key=lambda o: (-o['flip_backs'], o['key']))[:20]
    return base


def audit_chain(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    inline_records = spec.get('records')
    if inline_records is not None:
        if not isinstance(inline_records, list) \
                or len(inline_records) > MAX_LINES \
                or not all(isinstance(r, dict) for r in inline_records):
            raise ValueError('records must list JSON objects.')
        records = inline_records
        label, exists, malformed = 'inline', True, 0
    else:
        lines, label, exists = _read_lines(spec)
        if not exists:
            return dict(operation='live/audit_chain', path=label,
                        exists=False, records=0, malformed_lines=0,
                        chain_valid=None, event_counts={}, head_digest=None,
                        note='No audit file at this path; supply a '
                             'hash-chained JSONL trail (see audit_trail).')
        records, malformed = _parse_jsonl(lines)
    valid = malformed == 0 and audit_trail.verify_records(records)
    events = Counter()
    for record in records:
        payload = {k: v for k, v in record.items() if k not in ('prev', 'digest')}
        kind = payload.get('event') or payload.get('type') or 'unknown'
        events[str(kind)[:80]] += 1
    return dict(operation='live/audit_chain', path=label, exists=True,
                records=len(records), malformed_lines=malformed,
                chain_valid=bool(valid),
                event_counts=dict(events.most_common(20)),
                head_digest=records[-1].get('digest') if records else None,
                note='Chain verification proves integrity against casual '
                     'tampering/reordering (see audit_trail); a malformed '
                     'line makes the chain unverifiable, hence invalid.')


def _prediction(entry):
    if not isinstance(entry, dict) or 'outcome' not in entry:
        return None
    confidence = entry.get('confidence', entry.get('probability'))
    outcome = entry['outcome']
    if isinstance(confidence, bool) or isinstance(outcome, bool) \
            or not isinstance(confidence, (int, float)) \
            or not math.isfinite(confidence) or not 0 <= float(confidence) <= 1 \
            or outcome not in (0, 1):
        return None
    return dict(confidence=float(confidence), outcome=int(outcome))


def calibration_file(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    inline_records = spec.get('records')
    if inline_records is not None:
        if not isinstance(inline_records, list) \
                or not 1 <= len(inline_records) <= MAX_LINES:
            raise ValueError('records must list 1 to %d entries.' % MAX_LINES)
        predictions = [p for p in (_prediction(e) for e in inline_records)
                       if p is not None]
        label, exists, malformed = 'inline', bool(inline_records), \
            len(inline_records) - len(predictions)
        if not predictions:
            raise ValueError('No usable prediction records supplied.')
    else:
        lines, label, exists = _read_lines(spec)
        if not exists:
            return dict(operation='live/calibration_file', path=label,
                        exists=False, records_used=0, malformed_lines=0,
                        calibration=None,
                        note='No prediction file at this path; record '
                             'confidence/outcome JSONL to calibrate live.')
        parsed, malformed = _parse_jsonl(lines)
        predictions = [p for p in (_prediction(e) for e in parsed)
                       if p is not None]
        malformed += len(parsed) - len(predictions)
        if not predictions:
            raise ValueError('No usable prediction records in %s.' % label)
    calibrated = self_model.analyze(
        {'operation': 'calibrate', 'predictions': predictions})
    return dict(operation='live/calibration_file', path=label, exists=True,
                records_used=len(predictions), malformed_lines=malformed,
                calibration=calibrated,
                note='Calibration computed from recorded predictions via '
                     'self_model.calibrate (ECE/Brier/Platt).')


_OPERATIONS = {'settings_changes': settings_changes,
               'audit_chain': audit_chain,
               'calibration_file': calibration_file}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'settings_changes')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown live-records operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
