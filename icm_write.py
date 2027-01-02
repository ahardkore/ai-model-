"""Write-side ICM tools: a model may file its own memory, but only facts pass.

`cost-of-remembering`'s `lme/tools_write.py` answers a question the read-only
harness skips: can an agent *build* a brain, not just read one? It gives the
agent `write_file`, `edit_file`, `bash` and `done` and trusts the result.

Grove keeps the idea and drops the parts that do not survive a local dashboard:
no shell, and every write goes through a **fact gate** here. The gate is
mechanical, so the model is not asked to certify itself:

- a note is typed (`type:`) and starts as `status: stub`;
- a quote ``"line" (key 12:30)`` must be found, in order, in `sources/raw/`
  (same rules as `icm_quotes`, including cuts and negations);
- a bullet under "In their words" must be a cited quote;
- `[source: path]` and `[[path]]` citations must resolve inside the workspace;
- `_meta/keep-out.txt` phrases may not appear anywhere in the note;
- `status: verified` is only kept when all of the above hold; otherwise the
  note is stored as a stub and the reasons come back to the model, which can
  fix and retry. That is the "checked by the model to be factual" loop.

`verify()` re-runs the gate over a whole workspace and demotes notes to
`status: stale` when their evidence moved, which is the lifecycle `_meta/schema.md`
already describes. Raw sources are never writable: only `sources/raw/` owners
and imports put text there, so a quote always has something to check against.

Standard library only. Attribution: RinDig/cost-of-remembering (MIT),
`lme/tools_write.py`; card conventions from RinDig/icm-architect (MIT).
"""
import hashlib
import os
import re
from pathlib import Path

import icm_core
import icm_quotes

MAX_NOTE_CHARS = 24000
MAX_NOTES = 5000          # one workspace walk; `verify` reports when it is reached
MAX_WRITES = 200
STATUSES = ('stub', 'verified', 'stale', 'active', 'archived')
TYPES = frozenset({'note', 'record', 'concept', 'claim', 'plan', 'source',
                   'object', 'process', 'team', 'node', 'entry'})
PROTECTED_DIRS = frozenset({'_meta', '_tools', '_templates', '_archive', '.git'})
CATALOGS = frozenset({'agents.md', 'context.md', 'claude.md', 'gemini.md',
                      'index.md', '_index.md', 'log.md', 'readme.md'})
CITATION = re.compile(r'\[source:\s*([^\]]+)\]|\[\[([^\]|]+)(?:\|[^\]]*)?\]\]')
BULLET = re.compile(r'^\s*[-*]\s+(.*)$')


def _body(text):
    """Frontmatter dict plus body, without importing anyone else's parser."""
    meta, body = icm_core.frontmatter(text)
    return meta, body


def _rel_parts(rel):
    return [part for part in rel.split('/') if part]


def _is_catalog(rel):
    return rel.rsplit('/', 1)[-1].casefold() in CATALOGS


def _fatal(root, rel, content):
    """Problems that reject the write outright, before any fact checking."""
    problems = []
    if not isinstance(rel, str) or not isinstance(content, str):
        return ['a note needs a path and content']
    if not rel.endswith('.md'):
        problems.append('only markdown notes can be written')
    parts = _rel_parts(rel)
    if not parts:
        problems.append('give a path inside the workspace')
    if len(parts) > 4:
        problems.append('keep notes within four folders (the workspace root counts as one)')
    for part in parts[:-1]:
        if part in PROTECTED_DIRS:
            problems.append(f'`{part}/` is generated or protected; write working notes beside it instead')
    if parts[:2] == ['sources', 'raw']:
        problems.append('`sources/raw/` is verbatim source text; a note never rewrites it')
    if _is_catalog(rel):
        problems.append(f'`{parts[-1] if parts else rel}` is a generated catalog; it is rebuilt, never hand-written')
    if len(content.encode('utf-8')) > MAX_NOTE_CHARS:
        problems.append(f'a note is limited to {MAX_NOTE_CHARS} characters')
    text = content.strip()
    if not text.startswith('---'):
        problems.append('a note needs frontmatter with at least `type:` and `description:`')
    meta, _ = _body(text)
    kind = str(meta.get('type', '') or '').strip().casefold()
    if not kind:
        problems.append('frontmatter needs `type:` (one of ' + ', '.join(sorted(TYPES)) + ')')
    elif kind not in TYPES:
        problems.append(f'unknown type `{kind}`; use one of ' + ', '.join(sorted(TYPES)))
    if meta.get('status') is not None:
        state = str(meta.get('status', '')).strip().casefold()
        # An imported source card is a copy of its rows, so it is `verbatim`.
        allowed = STATUSES + ('verbatim',) if kind == 'source' else STATUSES
        if state not in allowed:
            problems.append('`status:` must be one of ' + ', '.join(allowed))
    return problems


def _cited(line):
    """Every path citation on a line, whether `[source: x]` or `[[x]]`."""
    return [(match.group(1) or match.group(2) or '').strip()
            for match in CITATION.finditer(line)]


def _check_target(root, rel, target):
    """Classify one citation as ``(state, problem or None)``.

    Only ``raw`` is evidence: a file under ``sources/raw/``, which no model write
    can change. Everything else may be cited, but proves nothing. A note that
    cites another model note, a row the gate cannot open, or an external link
    is not checked, so it cannot promote itself to verified.
    """
    raw = str(target).strip()
    if not raw:
        return 'empty', None
    if '<' in raw or '{' in raw:
        return 'placeholder', f'cites `{raw}`, which is a template placeholder, not a source'
    if raw.startswith(('http://', 'https://', 'mailto:')):
        return 'external', None
    # A database row is provenance, not a workspace path: importers write the
    # row out and name the table it came from. The gate cannot open the row.
    if '#' in raw and raw.split('#', 1)[0].endswith(('.db', '.sqlite', '.sqlite3')):
        return 'provenance', None
    path = raw.split('#', 1)[0].split('?', 1)[0].strip()
    if not path:
        return 'empty', None
    base = Path(root)
    for candidate in (base / path, (base / rel).parent / path):
        if candidate.is_file() and not candidate.is_symlink():
            try:
                parts = candidate.resolve().relative_to(base.resolve()).parts
            except ValueError:
                continue
            return ('raw' if parts[:2] == ('sources', 'raw') else 'file'), None
    return 'missing', f'cites `{target}`, which does not exist in this workspace'


def _settle(candidate, verdict):
    """A note that fails the gate may not keep claiming `status: verified`."""
    wanted = str(_body(candidate)[0].get('status', '')).strip().casefold()
    if wanted == 'verified' and verdict['status'] != 'verified':
        return _set_status(candidate, 'stub')
    return candidate


def audit(root, rel, content, *, sources=None, keep_out=None):
    """Run the fact gate on one note. Never raises, never writes.

    Returns ``{'ok', 'problems', 'rejects', 'status', 'citations', 'quotes',
    'warnings'}``. ``rejects`` are fatal (do not write), ``problems`` are the
    reasons a note cannot claim ``verified``.
    """
    root = Path(root)
    rejects = _fatal(root, rel, content)
    if rejects:
        return {'ok': False, 'rejects': rejects, 'problems': [], 'status': 'rejected',
                'citations': 0, 'quotes': 0, 'warnings': []}
    if sources is None:
        sources, _skipped = icm_quotes.load_sources(root)
    if keep_out is None:
        keep_out = icm_quotes.keep_out_patterns(root)
    body = _body(content)[1]
    wants_verified = str(_body(content)[0].get('status', '')).strip().casefold() == 'verified'
    problems, warnings, quotes, citations = [], [], 0, 0
    # 1. keep-out: a phrase that must never leave the room.
    for pattern in keep_out:
        hit = pattern.search(body) or pattern.search(icm_quotes._body_of(content))
        if hit:
            return {'ok': False, 'rejects': ['`_meta/keep-out.txt` covers this phrase: '
                                             + hit.group(0)],
                    'problems': [], 'status': 'rejected', 'citations': 0,
                    'quotes': 0, 'warnings': []}
    # 2. every quote must be found where it says it is. A quote that checks
    #    out is the only evidence a claim can have: it is checked word for word.
    checked = set()
    lines = body.splitlines()
    for index, line in enumerate(lines):
        for match in icm_quotes.QUOTE.finditer(line):
            text, key = match.group(1), match.group(2)
            citations += 1
            quotes += 1
            if key not in sources:
                problems.append(f'quote cites `{key}`, which is not in `sources/raw/`')
                continue
            error, warn, gaps = icm_quotes.check_quote(text, key, match.group(3), sources)
            if error:
                problems.append(f'quote {text[:40]!r}: {error}')
            else:
                checked.add(index)
            if warn:
                warnings.append(f'quote {text[:40]!r}: {warn}')
            if gaps and any(icm_quotes.NEGATION.search(gap) for gap in gaps):
                problems.append(f'quote {text[:40]!r}: a cut drops a negation')
    # 3. in a verified note every claim line must carry a checked quote. Under
    #    "In their words" the quote must also cite a real source key.
    inside = False
    for index, line in enumerate(lines):
        if line.lstrip().startswith('#'):
            inside = bool(icm_quotes.WORDS_HEADING.match(line.strip()))
            continue
        if not line.strip():
            continue
        if inside and BULLET.match(line):
            if not any(match.group(2) in sources for match in icm_quotes.QUOTE.finditer(line)):
                problems.append('a bullet under "In their words" has no cited quote: '
                                + line.strip()[:60])
        elif wants_verified and index not in checked:
            problems.append('a claim in a verified note has no quote checked against '
                            '`sources/raw/`: ' + line.strip()[:60])
    # 4. citations must resolve. A citation is provenance, never proof by itself.
    for line in lines:
        if line.lstrip().startswith('#'):
            continue
        for target in _cited(line):
            if not target:
                continue
            citations += 1
            _state, problem = _check_target(root, rel, target)
            if problem:
                problems.append(problem)
    if wants_verified and not checked:
        problems.append('`status: verified` needs at least one quote checked against `sources/raw/`')
    status = 'verified' if wants_verified and not problems else 'stub'
    return {'ok': True, 'rejects': [], 'problems': problems, 'status': status,
            'citations': citations, 'quotes': quotes, 'warnings': warnings}


def _set_status(content, status):
    """Rewrite (or add) the `status:` line in a note's frontmatter."""
    lines = content.splitlines()
    for index, line in enumerate(lines[:12]):
        if re.match(r'^status:\s*', line):
            lines[index] = f'status: {status}'
            return '\n'.join(lines) + ('\n' if content.endswith('\n') else '')
    if lines and lines[0].strip() == '---':
        return '\n'.join([lines[0], f'status: {status}', *lines[1:]]) + '\n'
    return content


def write(root, rel, content, *, sources=None, keep_out=None):
    """Gate one note and write it. Returns the verdict, never raises on content."""
    root = Path(root)
    try:
        rel = icm_core.safe_relative(rel, allow_root=False)
    except ValueError as error:
        return {'ok': False, 'path': str(rel), 'status': 'rejected', 'rejects': [str(error)],
                'problems': [], 'created': False, 'chars': 0, 'message': f'Rejected: {error}'}
    verdict = audit(root, rel, content, sources=sources, keep_out=keep_out)
    if verdict['rejects']:
        return {'ok': False, 'path': rel, 'status': 'rejected', 'rejects': verdict['rejects'],
                'problems': [], 'created': False, 'chars': 0,
                'message': 'Rejected: ' + '; '.join(verdict['rejects'])}
    target = root / rel
    existed = target.is_file()
    wanted = str(_body(content)[0].get('status', '')).strip().casefold()
    final = content
    if wanted == 'verified' and verdict['status'] != 'verified':
        final = _set_status(content, 'stub')
    elif not wanted:
        final = _set_status(content, verdict['status'])
    workspace = icm_core.Workspace(root)
    result = workspace.write_file(rel, final)
    if result.startswith(('Error:', 'No such')):
        return {'ok': False, 'path': rel, 'status': 'rejected', 'rejects': [result],
                'problems': [], 'created': False, 'chars': 0, 'message': result}
    state = verdict['status']
    if wanted and wanted != 'verified':
        state = wanted
    parts = [f"{'Overwrote' if existed else 'Created'} {rel} as {state}"]
    if verdict['quotes']:
        parts.append(f'{verdict["quotes"]} quote(s) verified')
    if verdict['problems']:
        parts.append(f'{len(verdict["problems"])} problem(s): ' + '; '.join(verdict['problems'][:3]))
    elif wanted == 'verified':
        parts.append('every quote and citation checked out')
    return {'ok': True, 'path': rel, 'status': state, 'rejects': [], 'problems': verdict['problems'],
            'warnings': verdict['warnings'], 'citations': verdict['citations'],
            'quotes': verdict['quotes'], 'created': not existed, 'chars': len(final),
            'message': '. '.join(parts) + '.'}


def append(root, rel, lines):
    """Add bullet lines to a note without duplicating ones already there.

    Used by importers and by the model when a fact belongs with facts it
    already wrote. Every new line still passes through the fact gate.
    """
    root = Path(root)
    try:
        rel = icm_core.safe_relative(rel, allow_root=False)
    except ValueError as error:
        return {'ok': False, 'path': str(rel), 'status': 'rejected', 'added': 0,
                'message': f'Rejected: {error}'}
    target = root / rel
    if not target.is_file():
        return {'ok': False, 'path': rel, 'status': 'missing', 'added': 0,
                'message': f'No such note: {rel}'}
    text = target.read_text(encoding='utf-8', errors='replace')
    existing = {line.strip() for line in text.splitlines()}
    fresh = []
    for line in lines:
        bullet = line if line.lstrip().startswith('- ') else f'- {str(line).strip()}'
        if bullet.strip() not in existing and bullet.strip() not in fresh:
            fresh.append(bullet.strip())
    if not fresh:
        return {'ok': True, 'path': rel, 'status': 'unchanged', 'added': 0,
                'message': f'{rel} already holds every one of those lines.'}
    candidate = text.rstrip('\n') + '\n' + '\n'.join(fresh) + '\n'
    verdict = audit(root, rel, candidate)
    if verdict['rejects']:
        return {'ok': False, 'path': rel, 'status': 'rejected', 'added': 0,
                'rejects': verdict['rejects'],
                'message': 'Rejected: ' + '; '.join(verdict['rejects'])}
    candidate = _settle(candidate, verdict)
    icm_core.Workspace(root).write_file(rel, candidate)
    return {'ok': True, 'path': rel, 'status': verdict['status'], 'added': len(fresh),
            'problems': verdict['problems'],
            'message': f'Added {len(fresh)} line(s) to {rel} as {verdict["status"]}.'
                       + (f' Problems: ' + '; '.join(verdict['problems'][:3]) if verdict['problems'] else '')}


def edit(root, rel, old, new):
    """Replace exactly one occurrence, the way `tools_write.edit_file` does."""
    root = Path(root)
    try:
        rel = icm_core.safe_relative(rel, allow_root=False)
    except ValueError as error:
        return {'ok': False, 'path': str(rel), 'status': 'rejected', 'message': f'Rejected: {error}'}
    target = root / rel
    if not target.is_file():
        return {'ok': False, 'path': rel, 'status': 'missing', 'message': f'No such note: {rel}'}
    if not isinstance(old, str) or not old:
        return {'ok': False, 'path': rel, 'status': 'rejected',
                'message': 'Rejected: give the exact text to replace.'}
    text = target.read_text(encoding='utf-8', errors='replace')
    count = text.count(old)
    if count == 0:
        return {'ok': False, 'path': rel, 'status': 'missing',
                'message': 'That exact text does not appear in the note.'}
    if count > 1:
        return {'ok': False, 'path': rel, 'status': 'ambiguous',
                'message': f'That text appears {count} times; include more context.'}
    candidate = text.replace(old, new, 1)
    verdict = audit(root, rel, candidate)
    if verdict['rejects']:
        return {'ok': False, 'path': rel, 'status': 'rejected',
                'rejects': verdict['rejects'],
                'message': 'Rejected: ' + '; '.join(verdict['rejects'])}
    candidate = _settle(candidate, verdict)
    icm_core.Workspace(root).write_file(rel, candidate)
    return {'ok': True, 'path': rel, 'status': verdict['status'],
            'problems': verdict['problems'],
            'message': f'Edited {rel}.' + (f' Problems: ' + '; '.join(verdict['problems'][:3])
                                           if verdict['problems'] else '')}


def _notes(root, limit=None):
    """Every typed note in the workspace, catalogs and templates excluded."""
    limit = MAX_NOTES if limit is None else limit
    root = Path(root)
    found = []
    for path in sorted(root.rglob('*.md')):
        rel = path.relative_to(root).as_posix()
        if any(part in PROTECTED_DIRS for part in _rel_parts(rel)):
            continue
        if _is_catalog(rel) or rel.startswith('sources/raw/'):
            # Verbatim source text has no claims to check, and a note never rewrites it.
            continue
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        meta, _ = _body(text)
        if not meta.get('type'):
            continue
        found.append((rel, text))
        if len(found) >= limit:
            break
    return found


def verify(root):
    """Re-check every typed note; demote the ones whose evidence moved.

    ``verified`` notes that no longer pass the gate become ``stale`` in place.
    Nothing else is rewritten, so a person's prose survives a check.
    """
    root = Path(root)
    if not root.is_dir():
        return {'ok': False, 'root': str(root), 'problems': ['Workspace folder does not exist.'],
                'notes': 0, 'verified': 0, 'stub': 0, 'active': 0, 'stale': 0, 'demoted': []}
    sources, source_problems = icm_quotes.load_sources(root)
    keep_out = icm_quotes.keep_out_patterns(root)
    counts = {'notes': 0, 'verified': 0, 'stub': 0, 'stale': 0, 'active': 0}
    stale, problems = [], list(source_problems)
    workspace = icm_core.Workspace(root)
    notes = _notes(root)
    if len(notes) >= MAX_NOTES:
        # Never report ok over notes that were not read.
        problems.append(f'The workspace has {MAX_NOTES} or more notes; only the first {MAX_NOTES} were checked.')
    for rel, text in notes:
        counts['notes'] += 1
        meta, _ = _body(text)
        state = str(meta.get('status', 'stub') or 'stub').strip().casefold()
        verdict = audit(root, rel, text, sources=sources, keep_out=keep_out)
        if verdict['rejects']:
            problems.append(f'{rel}: ' + '; '.join(verdict['rejects']))
        if state == 'verified' and (verdict['rejects'] or verdict['problems']):
            reason = (verdict['rejects'] or verdict['problems'])[0]
            workspace.write_file(rel, _set_status(text, 'stale'))
            stale.append({'path': rel, 'reason': reason})
            counts['stale'] += 1
            continue
        if state == 'verified':
            counts['verified'] += 1
        elif state == 'stale':
            counts['stale'] += 1
        elif state in ('active', 'archived', 'verbatim'):
            counts['active'] += 1
        else:
            counts['stub'] += 1
        problems.extend(f'{rel}: {problem}' for problem in verdict['problems'][:5])
    return {'ok': not problems, 'root': str(root), 'problems': problems[:200],
            'notes': counts['notes'], 'verified': counts['verified'],
            'stub': counts['stub'], 'active': counts['active'],
            'stale': counts['stale'], 'demoted': stale[:60]}


WRITE_TOOLS = [
    {'name': 'memory_write',
     'description': ('Create or replace a typed markdown note. Frontmatter needs `type:` and '
                     '`description:`; `status: verified` only survives when every quote is found '
                     'in `sources/raw/` and every citation resolves, otherwise the note is kept '
                     'as a stub with the reasons returned.'),
     'input_schema': {'type': 'object',
                      'properties': {'path': {'type': 'string',
                                              'description': 'Path inside the workspace, e.g. topics/acme.md'},
                                     'content': {'type': 'string', 'description': 'Full note, frontmatter first'}},
                      'required': ['path', 'content']}},
    {'name': 'memory_edit',
     'description': 'Replace one exact string in a note. The string must appear exactly once.',
     'input_schema': {'type': 'object',
                      'properties': {'path': {'type': 'string'}, 'old': {'type': 'string'},
                                     'new': {'type': 'string'}},
                      'required': ['path', 'old', 'new']}},
    {'name': 'memory_append',
     'description': 'Add bullet lines to an existing note, skipping lines it already holds.',
     'input_schema': {'type': 'object',
                      'properties': {'path': {'type': 'string'},
                                     'lines': {'type': 'array', 'items': {'type': 'string'}}},
                      'required': ['path', 'lines']}},
    {'name': 'memory_verify',
     'description': 'Re-check every note against its sources; notes whose evidence moved become stale.',
     'input_schema': {'type': 'object', 'properties': {}}},
    {'name': 'memory_done',
     'description': 'Finish filing. Say in one line what you recorded and why.',
     'input_schema': {'type': 'object',
                      'properties': {'note': {'type': 'string'}}, 'required': ['note']}},
]


class Writer:
    """A workspace the model may write to, with the gate on every verb."""

    def __init__(self, root, *, budget_chars=60000):
        self.root = Path(root)
        self.budget_chars = budget_chars
        self.writes = []
        self.rejections = []
        self.calls = []
        self.notes = []
        self.sources, self.source_problems = icm_quotes.load_sources(self.root)
        self.keep_out = icm_quotes.keep_out_patterns(self.root)
        self._written_chars = 0
        self._attempts = 0

    def dispatch(self, name, args):
        args = args if isinstance(args, dict) else {}
        self.calls.append({'tool': name, 'args': {k: v for k, v in args.items() if k != 'content'}})
        if name in ('memory_write', 'memory_edit', 'memory_append'):
            self._attempts += 1
            if self._attempts > MAX_WRITES:
                return 'Write limit reached; finish and call memory_done.'
        if name == 'memory_write':
            if self._written_chars > self.budget_chars:
                return 'Write budget exhausted; finish and call memory_done.'
            result = write(self.root, args.get('path'), args.get('content', ''),
                           sources=self.sources, keep_out=self.keep_out)
        elif name == 'memory_edit':
            result = edit(self.root, args.get('path'), args.get('old', ''), args.get('new', ''))
        elif name == 'memory_append':
            lines = args.get('lines')
            if isinstance(lines, str):
                lines = [lines]
            if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
                return 'Error: lines must be a list of strings.'
            result = append(self.root, args.get('path'), lines[:60])
        elif name == 'memory_verify':
            result = verify(self.root)
            return (f'{result["notes"]} note(s): {result["verified"]} verified, '
                    f'{result["stub"]} stub, {result["stale"]} stale.'
                    + (f' First problem: {result["problems"][0]}' if result['problems'] else ''))
        elif name == 'memory_done':
            self.notes.append(str(args.get('note') or '')[:200])
            return 'Filed.'
        else:
            return f'Unknown tool: {name}'
        if result.get('ok'):
            self.writes.append(result['path'])
            self._written_chars += len(str(args.get('content') or ''))
        else:
            self.rejections.append({'path': result.get('path'), 'message': result.get('message')})
        return str(result.get('message') or 'done')

    def snapshot(self):
        files, total = [], 0
        for rel, _ in icm_core._iter_files(self.root):
            try:
                total += os.path.getsize(self.root / rel)
            except OSError:
                continue
            files.append(rel)
        return {'n_files': len(files), 'total_bytes': total, 'files': sorted(files)[:200]}


def digest(text):
    """Stable short fingerprint, used by importers to spot unchanged sources."""
    return hashlib.sha256(str(text).encode('utf-8', 'replace')).hexdigest()[:12]
