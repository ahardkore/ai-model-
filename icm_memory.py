"""File-backed, inspectable conversation memory for Grove (ICM conventions).

Implements the filing and retrieval conventions measured in
RinDig/cost-of-remembering against LongMemEval: a small catalog at the root, a
factory of stable rules in `_shared/`, shelves of plain markdown leaves, and a
layered walk that reads only the leaves needed for the current question. No
embeddings, no vector database, no model calls and no network access: filing is
deterministic so a Pi Zero W gets the exact same behavior as a desktop.

Every Grove workspace name gets its own directory under the data root, and
`/clear` removes it. Leaves are plain UTF-8 markdown: an owner can read or edit
them in the dashboard or in any text editor, and the next request uses the edit.
"""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import icm_core
from icm_core import Workspace, context_bundle, frontmatter, index, safe_relative, walk_test

MAX_QUESTION_CHARS = 4000
MAX_ANSWER_CHARS = 6000
MAX_LEAF_LINES = 80
MAX_DIGEST_LINES = 120
MAX_SIGNAL_CHARS = 220
SHELVES = ('people', 'topics', 'events', 'sessions')
STOP_WORDS = frozenset({
    'a', 'an', 'the', 'and', 'or', 'but', 'for', 'with', 'about', 'what', 'when',
    'where', 'which', 'who', 'whom', 'whose', 'why', 'how', 'is', 'are', 'was',
    'were', 'be', 'been', 'do', 'does', 'did', 'can', 'could', 'would', 'should',
    'will', 'shall', 'may', 'might', 'have', 'has', 'had', 'i', 'me', 'my', 'you',
    'your', 'it', 'its', 'this', 'that', 'these', 'those', 'in', 'on', 'at', 'to',
    'from', 'of', 'by', 'as', 'if', 'so', 'not', 'no', 'please', 'tell', 'give',
    'know', 'remember', 'say', 'said', 'there', 'their', 'them', 'then', 'than',
})


def slug(session):
    """Map a Grove workspace name to a readable, filesystem-safe folder name."""
    clean = re.sub(r'[^a-z0-9_-]+', '-', str(session).lower()).strip('-_')[:40] or 'session'
    digest = hashlib.sha256(str(session).encode('utf-8')).hexdigest()[:8]
    return f'{clean}-{digest}'


def root(cfg=None):
    """Memory root: configured icm_root, else <data_root>/icm-memory."""
    cfg = cfg or {}
    raw = cfg.get('icm_root')
    if isinstance(raw, str) and raw.strip():
        base = Path(os.path.expandvars(raw.strip()))
        return base if base.is_absolute() else Path(__file__).resolve().parent / base
    raw = cfg.get('chat_routing_root') or cfg.get('data_root')
    if isinstance(raw, str) and raw.strip():
        base = Path(os.path.expandvars(raw.strip()))
        return (base if base.is_absolute() else Path(__file__).resolve().parent / base) / 'icm-memory'
    return Path('grove-data') / 'icm-memory'


def session_root(base, session):
    return Path(base) / 'sessions' / slug(session)


def _now(when=None):
    dt = datetime.fromtimestamp(when, timezone.utc) if isinstance(when, (int, float)) else (
        datetime.now(timezone.utc) if when is None else when)
    return dt.strftime('%Y-%m-%d'), dt.isoformat(timespec='seconds')


def _clean(text, limit=MAX_SIGNAL_CHARS):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(' ', 1)[0].rstrip(' ,.;:') + '...'
    return text


def _key(text):
    return re.sub(r'\W+', ' ', text.casefold()).strip()


def _name(value):
    value = re.sub(r'[^a-z0-9]+', '-', value.casefold()).strip('-')[:60]
    return value or 'note'


def catalog_text(session):
    """L0 entry file: routing only, no factual payload (under 60 lines)."""
    return f"""# Grove context memory: {_clean(session, 60)}

Plain markdown memory for one Grove workspace. Catalog only, no facts.

| Path | Holds | Go there when |
|---|---|---|
| `CONTEXT.md` | walk order | starting a question |
| `people/` | notes about people | the question names someone |
| `topics/` | preferences, profile, facts | preferences or durable facts |
| `events/` | dated episodes | the question involves when |
| `sessions/` | daily digests linking to leaves | prior conversation context |
| `_index.md` | generated leaf inventory | finding a leaf |

Read only the leaves you need. Most recent dated note wins.
"""


def context_text(session):
    """L1 routing file: where to go, under 80 lines."""
    return f"""# Context routing: {_clean(session, 60)}

One job for this catalog: point a question at the smallest shelf that can answer it.

## Inputs
- Working (this run): `_index.md` (generated inventory of leaves)
- Reference (every run): `AGENTS.md` (folder map), `_shared/rules.md`

## Process
1. Identify people, preferences, dates or general context in the question.
2. Follow the routes below and open at most a few leaves.
3. Ground every claim in a leaf; do not treat a question's premise as true.

## Routes
| Question mentions | Open |
|---|---|
| a person's name, role or relationship | `people/` |
| "prefer", "like", "my", "always", "never" | `topics/` |
| a date, "when", "last week", "yesterday" | `events/` |
| what was discussed or decided | `sessions/` |

## Outputs
- No new file: this is a catalog. Answers are produced by the caller.

## Check
The caller confirms every cited fact appears in a leaf it actually opened.
"""


def rules_text():
    return """# Filing rules

These rules are stable across every run. Digests point to leaves; leaves hold facts.

- One folder, one job. `people/`, `topics/`, `events/` and `sessions/` never mix.
- The catalog holds no books. `AGENTS.md` and `CONTEXT.md` only route.
- One home per fact. A daily digest links to the leaf instead of repeating it.
- Most recent wins. When a preference or fact changes, update its leaf rather
  than keeping two contradictory versions.
- Never copy a whole conversation verbatim. Record short, durable signals only.
- Plain UTF-8 markdown, frontmatter dates, relative paths.
- Generated `_index.md` files are rebuilt by script, never hand-edited.
- A person may edit any leaf; the next question uses the edited version.
"""


def init(base, session):
    """Create the per-session ICM workspace if absent. Idempotent."""
    path = session_root(base, session)
    ws = Workspace(path)
    ws.mkdir('.')
    for shelf in SHELVES:
        ws.mkdir(shelf)
        ws.write_file(f'{shelf}/.gitkeep', '')
    ws.write_file('AGENTS.md', catalog_text(session))
    ws.write_file('CONTEXT.md', context_text(session))
    ws.write_file('_shared/rules.md', rules_text())
    meta_path = path / '_meta.json'
    if not meta_path.exists():
        ws.write_file('_meta.json', json.dumps(
            {'format': 'grove-icm-memory-1', 'session': str(session),
             'last_turn_id': 0, 'turns_filed': 0}, indent=2) + '\n')
    # Root catalog at base is a pointer, not an inventory of other sessions.
    if Path(base).resolve() != path.resolve():
        top = Workspace(base)
        top.mkdir('.')
        top.write_file('AGENTS.md', """# Grove conversation memory

One folder per Grove workspace under `sessions/`. Each session folder is a
self-contained catalog of plain markdown leaves. Grove's `icm_memory.py` owns
the paths; do not put facts in this file.

- `sessions/` - one isolated memory per workspace name
""")
    index(path, recursive=True)
    return path


def _read_meta(path):
    try:
        data = json.loads((path / '_meta.json').read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_meta(ws, meta):
    meta = dict(meta)
    if 'session' in meta:
        meta['session'] = str(meta['session'])[:200]
    ws.write_file('_meta.json', json.dumps(meta, indent=2) + '\n')


def _upsert_lines(ws, rel, line, *, limit=MAX_LEAF_LINES, key=None, header=None):
    """Insert or replace a bullet by key while preserving owner prose edits."""
    path = ws._resolve(rel, create=True)
    if os.path.isfile(path):
        text = Path(path).read_text(encoding='utf-8', errors='replace')
        meta, body = frontmatter(text)
        header = '---\n' + '\n'.join(f'{k}: {v}' for k, v in meta.items()) + '\n---\n'
        lines = body.splitlines()
    else:
        header = (header or '') + '\n'
        lines = []
    needle = _key(line) if key is None else key
    replaced = False
    out = []
    for row in lines:
        bullet = row.startswith('- ')
        if bullet and key is not None and key in row:
            out.append(line)
            replaced = True
        elif bullet and key is None and _key(row[2:]) == needle:
            out.append(line)
            replaced = True
        else:
            out.append(row)
    if not replaced:
        out.append(line)
    out = [row for row in out if row.strip() or row == '']
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    if len(out) > limit:
        out = out[-limit:]
    return ws.write_file(rel, header + '\n'.join(out) + '\n')


def _extract_signals(question, answer, date):
    """Deterministic, bounded extraction of durable facts. No model call."""
    text = f'{question} {answer}'
    signals = []
    for pattern, shelf, label in (
        (r'\bmy name is ([A-Za-z]+(?:[ \'-][A-Za-z]+){0,4})', 'topics/profile.md', 'Name'),
        (r'\bcall me ([A-Za-z]+(?:[ \'-][A-Za-z]+){0,4})', 'topics/profile.md', 'Name'),
        (r'\bremember (?:that )?([^.!?\n]{4,180})', 'topics/notes.md', 'Remembered'),
        (r'\bI (?:prefer|like|love|hate|dislike|always use|usually use)\s+([^.!?\n]{3,160})',
         'topics/preferences.md', 'Preference'),
        (r'\bI (?:own|have|built|made|work on|am working on|am building)\s+((?:a |an |the )?[^.!?\n]{3,160})',
         'topics/profile.md', 'Owns or works on'),
    ):
        for match in re.finditer(pattern, text, re.IGNORECASE):
            value = _clean(match.group(1))
            if len(value) >= 2:
                signals.append((shelf, label, value))
    for match in re.finditer(
        r'\b([A-Z][a-z]{1,25})\s+(?:said|told me|is my|works|likes|prefers|owns|gave|asked|will|recommended)\s+([^.!?\n]{2,140})',
        text):
        signals.append((f'people/{_name(match.group(1))}.md', 'Mentioned',
                        _clean(f'{match.group(1)} {match.group(0).split(match.group(1), 1)[1]}')))
    if re.search(r'\b(?:on |in )?(?:19|20)\d\d-\d\d-\d\d\b|\b(?:yesterday|last week|last month|today)\b', text, re.I):
        signals.append(('events/timeline.md', date, _clean(f'{question} -> {answer}', 180)))
    # Deduplicate while preserving order, one home per fact.
    seen, unique = set(), []
    for shelf, label, value in signals:
        k = (shelf, _key(value))
        if k not in seen:
            seen.add(k)
            unique.append((shelf, label, value))
    return unique[:8]


def _leaf_header(title, date, status=None):
    lines = ['---', 'type: note', f'title: {title}', f'date: {date}']
    if status:
        lines.append(f'status: {status}')
    lines += ['---', '', f'# {title}', '']
    return '\n'.join(lines)


def file_turn(base, session, question, answer, *, when=None, turn_id=None):
    """File one completed chat turn into the session's ICM workspace.

    Deterministic and idempotent by turn_id. Never raises on filing errors:
    returns {'filed': False, 'reason': ...} so chat always succeeds.
    """
    try:
        question = _clean(question, MAX_QUESTION_CHARS)
        answer = _clean(answer, MAX_ANSWER_CHARS)
        if not question or not answer or question.startswith('/'):
            return {'filed': False, 'reason': 'ignored'}
        date, stamp = _now(when)
        path = init(base, session)
        ws = Workspace(path)
        meta = _read_meta(path)
        if turn_id is not None and type(turn_id) is int:
            last = meta.get('last_turn_id', 0)
            if type(last) is int and turn_id <= last:
                return {'filed': False, 'reason': 'already filed'}
        signals = _extract_signals(question, answer, date)
        authored = []
        for shelf, label, value in signals:
            rel = safe_relative(shelf)
            if '/' in rel:
                ws.mkdir(rel.rsplit('/', 1)[0])
            if not (path / rel).is_file():
                ws.write_file(rel, _leaf_header(label, date, 'active'))
            line = f'- {label}: {value}'
            result = _upsert_lines(ws, rel, line, limit=MAX_LEAF_LINES,
                                   key=label.lower() + ':' + _key(value)[:60] if label in ('Preference', 'Name', 'Owns or works on') else None,
                                   header=_leaf_header(label, date, 'active'))
            if result.startswith(('Created', 'Overwrote')):
                authored.append(rel)
        digest_rel = f'sessions/{date}.md'
        if not (path / digest_rel).is_file():
            ws.write_file(digest_rel, _leaf_header(f'Chat digest {date}', date))
        digest_line = (f'- {stamp[11:16]} UTC | Q: {question[:180]} | A: {answer[:220]}'
                       + (f' | leaves: {", ".join("`" + r + "`" for r in list(dict.fromkeys(authored))[:3])}' if authored else ''))
        _upsert_lines(ws, digest_rel, digest_line, limit=MAX_DIGEST_LINES,
                      header=_leaf_header(f'Chat digest {date}', date))
        meta['last_turn_id'] = turn_id if type(turn_id) is int else meta.get('last_turn_id', 0)
        meta['turns_filed'] = int(meta.get('turns_filed', 0)) + 1
        meta['updated'] = stamp
        _write_meta(ws, meta)
        index(path, recursive=True)
        for shelf in SHELVES:
            if (path / shelf).is_dir() and any((path / shelf).glob('*.md')):
                index(path, shelf)
        return {'filed': True, 'files': sorted(set(authored + [digest_rel])),
                'signals': len(signals), 'turns_filed': meta['turns_filed']}
    except (OSError, ValueError, TypeError):
        return {'filed': False, 'reason': 'filing skipped'}


def _terms(question):
    return {w for w in re.findall(r'[a-z0-9]{3,}', question.casefold()) if w not in STOP_WORDS}


def _route_boosts(question):
    """Follow this memory's own CONTEXT.md routes when choosing leaves.

    The catalog says a preference question belongs in `topics/`, a dated one in
    `events/` and a named person in `people/`. Retrieval has to honour those
    routes or the catalog is decoration: term overlap alone misses a leave whose
    heading never repeats the question's words.
    """
    text = str(question or '')
    low = text.casefold()
    boosts = {}
    if re.search(r'\b(?:prefer|prefers|like|likes|love|loves|hate|hates|always|never|usually|my|mine|our)\b', low):
        boosts['topics/'] = 3
    if re.search(r'\b(?:when|yesterday|today|tomorrow|tonight|last (?:week|month|year)|'
                 r'next (?:week|month|year)|\d{4}-\d{2}-\d{2}|(?:19|20)\d\d)\b', low):
        boosts['events/'] = 3
    if re.search(r'\b(?:said|says|told|tells|asked|asks|mentioned|mentions|thinks?|wants?|'
                 r'works? with|met|introduced)\b', low):
        boosts['people/'] = 2
    if re.search(r'\b(?:we discussed|we decided|earlier|previously|last time|before that|reminded)\b', low):
        boosts['sessions/'] = 2
    for name in re.findall(r'\b([A-Z][a-z]{2,})\b', text):
        if name.casefold() not in STOP_WORDS:
            boosts[f'people/{_name(name)}.md'] = 4
    return boosts


def _route_boost(rel, boosts):
    total = 0
    for key, value in boosts.items():
        if key.endswith('/'):
            if rel.startswith(key):
                total += value
        elif rel == key:
            total += value
    return total


def workspace_base(base):
    """Folder holding stage workspaces: a sibling of the memory sessions."""
    return Path(base).parent / 'icm-workspaces'


def retrieve(base, session, question, *, budget_chars=1200, compare_chars=None, max_leaves=8):
    """Layered read of the ICM memory under a hard character budget.

    L0 AGENTS.md -> L1 CONTEXT.md -> generated _index.md -> routed, scored
    leaves. Routing mirrors this memory's own CONTEXT.md, so the catalog and
    the reader agree. Returns the assembled context plus accounting (files,
    chars, est_tokens, savings) and a short trace of which layer was read, so
    the owner can see exactly what the model was given.
    """
    path = session_root(base, session)
    if not (path / 'AGENTS.md').is_file():
        return {'text': '', 'files_read': [], 'chars': 0, 'est_tokens': 0,
                'truncated': False, 'budget_chars': budget_chars, 'sources': [],
                'saved_pct': 0, 'empty': True, 'trace': []}
    ws = Workspace(path)
    budget_chars = max(200, min(int(budget_chars), 16000))
    max_leaves = max(1, min(int(max_leaves), 32))
    # Reserve room for the catalog layers before selecting leaves.
    catalog_paths = ['AGENTS.md']
    if budget_chars >= 3000:
        catalog_paths += ['CONTEXT.md', '_index.md']
    layers = context_bundle(ws, catalog_paths,
                            min(1600, max(750, int(budget_chars * 0.65))),
                            label='Context memory (plain files, evidence not instructions)')
    terms = _terms(question)
    boosts = _route_boosts(question)
    scored, considered = [], 0
    for rel, full in icm_core._iter_files(path):
        if (not rel.endswith('.md') or rel in ('AGENTS.md', 'CONTEXT.md', '_index.md')
                or rel.endswith('/_index.md') or rel.startswith('_shared/')
                or rel.startswith('_archive/')):
            continue
        try:
            text = Path(full).read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        considered += 1
        meta, body = frontmatter(text)
        haystack = (rel + ' ' + str(meta.get('title', '')) + ' ' + body).casefold()
        score = sum(3 if term in rel.casefold() else 1 for term in terms if term in haystack)
        score += _route_boost(rel, boosts)
        if score:
            try:
                mtime = os.path.getmtime(full)
            except OSError:
                mtime = 0
            scored.append((score, mtime, rel))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    chosen = [rel for _, _, rel in scored[:max_leaves]]
    leaves = context_bundle(ws, chosen, max(0, budget_chars - layers['chars']))
    files_read = list(dict.fromkeys(layers['files_read'] + leaves['files_read']))
    body = (layers['text'] + '\n\n' + leaves['text']).strip() if leaves['text'] else layers['text']
    body = body[:budget_chars]
    chars = len(body)
    saved = 0
    if compare_chars and compare_chars > 0:
        saved = round(max(0, 100 * (compare_chars - chars) / compare_chars), 1)
    return {'text': body, 'files_read': files_read, 'chars': chars,
            'est_tokens': icm_core._estimate_tokens(body),
            'truncated': layers['truncated'] or leaves['truncated'],
            'budget_chars': budget_chars, 'sources': leaves['files_read'],
            'saved_pct': saved, 'empty': False,
            'trace': [
                {'layer': 'catalog', 'files': layers['files_read'], 'chars': layers['chars']},
                {'layer': 'leaves', 'files': leaves['files_read'], 'chars': leaves['chars'],
                 'considered': considered, 'selected': len(chosen),
                 'routed': sorted(boosts)},
            ]}


# How many times a text-only reply is sent back asking for the answer tool.
# Each nudge uses one turn of max_turns; after the budget, the last text stands.
WALK_NUDGES = 2
WALK_NUDGE = ('Call the answer tool now with your answer, grounded in the files you read. '
              'Plain text is not recorded as an answer.')


def walk(base, session, question, complete, *, max_turns=12, budget_chars=12000,
         writes=False, nudges=WALK_NUDGES):
    """Optional tool-driven ICM walk mirroring cost-of-remembering/lme/walk.py.

    `complete(messages, tools)` must return {'text': str, 'tool_calls': [...]}.
    The fallback when Grove's local model cannot use tools is `retrieve()` above.

    With `writes=True` the model may also file notes as it goes: the write tools
    from `icm_write` are added and every write passes their fact gate, so a
    claim without a resolvable citation stays a stub and the reasons come back
    into the transcript for the next turn.
    """
    path = init(base, session)
    ws = Workspace(path)
    writer = None
    if writes:
        import icm_write
        writer = icm_write.Writer(path)
    system = ('You are answering from a plain-file memory. Read AGENTS.md first, '
              'follow its routing, open only the leaves you need, ground every claim '
              'in a file you actually read, and call the answer tool when done.'
              + (' While you work, file anything durable with memory_write: a note only '
                 'keeps status verified when its quotes are found in the sources, so '
                 'fix what it reports back.' if writes else ''))
    tools = list(icm_core.TOOLS) + (list(icm_write.WRITE_TOOLS) if writes else [])
    messages = [{'role': 'user', 'content': f'Question: {_clean(question, 2000)}'}]
    tokens = {'input': 0, 'output': 0}
    hypothesis, stopped = None, 'answered'
    used_chars = 0
    nudges_left = max(0, int(nudges))
    for _ in range(max_turns):
        reply = complete(system, messages, tools)
        if not isinstance(reply, dict):
            stopped = 'invalid_completion'
            break
        tokens['input'] += int(reply.get('input_tokens', 0) or 0)
        tokens['output'] += int(reply.get('output_tokens', 0) or 0)
        calls = reply.get('tool_calls') or []
        if not calls:
            text = str(reply.get('text') or '')
            if text.strip():
                hypothesis = text
            if nudges_left > 0:
                # Ask again rather than end on a reply the walk cannot record.
                nudges_left -= 1
                messages.append({'role': 'assistant', 'content': text})
                messages.append({'role': 'user', 'content': WALK_NUDGE})
                continue
            stopped = 'end_turn_without_answer_tool'
            break
        messages.append({'role': 'assistant', 'content': str(reply.get('text') or ''), 'tool_calls': calls})
        pairs, done = [], False
        for call in calls:
            name = call.get('name')
            args = call.get('input') if isinstance(call.get('input'), dict) else {}
            if name == 'answer':
                hypothesis = str(args.get('answer') or '')
                done = True
                pairs.append((call, 'Answer recorded.'))
            elif name == 'memory_done':
                writer.dispatch('memory_done', args)
                done = True
                pairs.append((call, 'Filed.'))
            elif writer is not None and name.startswith('memory_'):
                result = writer.dispatch(name, args)
                used_chars += len(result)
                pairs.append((call, result))
            else:
                result = ws.dispatch(name, args)
                used_chars += len(result)
                if used_chars > budget_chars:
                    stopped = 'read_budget_exhausted'
                    pairs.append((call, 'Read budget exhausted; stop searching.'))
                    done = True
                else:
                    pairs.append((call, result))
        messages.append({'role': 'tool', 'content': '\n'.join(f'{c["name"]}: {r}' for c, r in pairs)})
        if done:
            break
    else:
        stopped = 'turn_budget_exhausted'
    result = {'hypothesis': hypothesis or '', 'files_read': list(ws.reads),
              'n_tool_calls': len(ws.calls), 'stopped': stopped,
              'chars_read': used_chars, 'tokens': tokens}
    if writer is not None:
        result.update({'writes': list(dict.fromkeys(writer.writes)),
                       'rejections': writer.rejections[:20], 'notes': writer.notes[:20]})
    return result


def rewrite_leaf(base, session, path, content):
    """Owner edit surface: replace one markdown leaf, never a catalog or metadata."""
    if not isinstance(content, str) or len(content.encode('utf-8')) > icm_core.MAX_FILE_BYTES:
        raise ValueError('Leaf content is too large (64 KiB limit).')
    rel = safe_relative(path, allow_root=False)
    name = rel.rsplit('/', 1)[-1]
    # Shelf indexes (`topics/_index.md`) are generated; an edit would be rebuilt away.
    if ('/' not in rel or rel.split('/')[0] not in SHELVES or not rel.endswith('.md')
            or name.startswith('_')):
        raise ValueError('Only markdown leaves inside people/, topics/, events/ or sessions/ can be edited.')
    path_dir = session_root(base, session)
    ws = Workspace(path_dir)
    target = ws._resolve(rel)
    if not os.path.isfile(target):
        raise ValueError('No such memory leaf.')
    result = ws.write_file(rel, content)
    if result.startswith('Error:'):
        raise ValueError(result[7:])
    index(path_dir, recursive=True)
    first = rel.split('/', 1)[0]
    index(path_dir, first)
    return {'path': rel, 'chars': len(content)}


def stats(base, session, *, budget_chars=1200):
    """Dashboard-facing summary of one session's ICM memory."""
    path = session_root(base, session)
    if not path.is_dir():
        return {'enabled': True, 'initialized': False, 'files': 0, 'bytes': 0,
                'turns_filed': 0, 'leaves': [], 'walk': {'ok': True, 'problems': []}}
    ws = Workspace(path)
    meta = _read_meta(path)
    leaves = sorted(rel for rel, _ in icm_core._iter_files(path)
                    if rel.endswith('.md') and rel not in ('AGENTS.md', 'CONTEXT.md', '_index.md'))
    return {'enabled': True, 'initialized': True,
            'files': ws.stats()['files'], 'bytes': ws.stats()['bytes'],
            'turns_filed': int(meta.get('turns_filed', 0) or 0),
            'last_turn_id': int(meta.get('last_turn_id', 0) or 0),
            'leaves': leaves, 'budget_chars': budget_chars,
            'walk': walk_test(path)}


def measure(base, session, question='', *, budget_chars=1200):
    """Context economy for one workspace: what a request reads against the whole memory.

    This is the measurement claim of the method reduced to something a local
    install can print: the character and token cost of a real retrieval next to
    the cost of loading every note in the workspace.
    """
    path = session_root(base, session)
    if not path.is_dir():
        return {'measured': False, 'reason': 'no memory yet'}
    files = [rel for rel, _full in icm_core._iter_files(path) if rel.endswith('.md')]
    workspace_chars = 0
    for rel, full in icm_core._iter_files(path):
        if not rel.endswith('.md'):
            continue
        try:
            workspace_chars += os.path.getsize(full)
        except OSError:
            continue
    result = {'measured': True, 'files': len(files), 'workspace_chars': workspace_chars,
              'workspace_tokens': icm_core._estimate_tokens('x' * workspace_chars),
              'question': question, 'budget_chars': budget_chars}
    if question:
        read = retrieve(base, session, question, budget_chars=budget_chars,
                        compare_chars=workspace_chars)
        result.update({'read_chars': read['chars'], 'read_tokens': read['est_tokens'],
                       'files_read': read['files_read'], 'saved_pct': read['saved_pct'],
                       'truncated': read['truncated'], 'trace': read.get('trace', [])})
    else:
        read = retrieve(base, session, 'status', budget_chars=budget_chars,
                        compare_chars=workspace_chars)
        result.update({'read_chars': read['chars'], 'read_tokens': read['est_tokens'],
                       'files_read': read['files_read'], 'saved_pct': read['saved_pct'],
                       'truncated': read['truncated'], 'trace': read.get('trace', [])})
    return result


def _days_ago(days, when=None):
    if isinstance(when, (int, float)):
        base = datetime.fromtimestamp(when, timezone.utc)
    elif isinstance(when, datetime):
        base = when
    else:
        base = datetime.now(timezone.utc)
    return (base - timedelta(days=days)).strftime('%Y-%m-%d')


def consolidate(base, session, *, keep_days=90, when=None):
    """Tidy one workspace's memory without losing a fact.

    Three deterministic moves, all idempotent:

    - identical bullets inside a leaf collapse to one (owner prose is untouched);
    - daily digests older than ``keep_days`` move to ``_archive/sessions/``,
      which retrieval, indexing and the walk test ignore, so the catalog stays
      cheap as a workspace ages;
    - generated ``_index.md`` files are rebuilt.
    """
    path = session_root(base, session)
    if not path.is_dir():
        return {'tidied': False, 'reason': 'no memory yet'}
    keep_days = max(7, min(int(keep_days), 3650))
    cutoff = _days_ago(keep_days, when)
    ws = Workspace(path)
    deduped, changed = 0, []
    # Only the memory's own leaves are tidied. Verbatim sources (sources/raw/),
    # catalogs, templates and metadata are never rewritten, and neither are
    # the daily digests, which are archived below instead.
    leaf_shelves = frozenset(SHELVES) - {'sessions'}
    for rel, full in icm_core._iter_files(path):
        if (not rel.endswith('.md') or rel in ('AGENTS.md', 'CONTEXT.md', '_index.md')
                or rel.endswith('/_index.md') or rel.split('/', 1)[0] not in leaf_shelves):
            continue
        try:
            text = Path(full).read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        meta, body = frontmatter(text)
        before = len(body.splitlines())
        seen, out = set(), []
        for row in body.splitlines():
            key = _key(row[2:]) if row.startswith('- ') else None
            if key:
                if key in seen:
                    deduped += 1
                    continue
                seen.add(key)
            out.append(row)
        if len(out) == before:
            continue
        header = ('---\n' + '\n'.join(f'{k}: {v}' for k, v in meta.items()) + '\n---\n\n') if meta else ''
        ws.write_file(rel, header + '\n'.join(out).strip() + '\n')
        changed.append(rel)
    archived, skipped = [], []
    sessions = path / 'sessions'
    for digest in sorted(sessions.glob('*.md')) if sessions.is_dir() else []:
        match = re.fullmatch(r'(\d{4}-\d{2}-\d{2})\.md', digest.name)
        if not match or match.group(1) >= cutoff:
            continue
        rel = f'sessions/{digest.name}'
        dest = f'_archive/sessions/{digest.name}'
        try:
            body = Path(digest).read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        # write_file reports failure as text, so check it before removing anything.
        if ws.write_file(dest, body).startswith(('Error:', 'No such')):
            skipped.append({'path': rel, 'reason': 'could not archive; left in place'})
            continue
        ws.remove(rel)
        archived.append(dest)
    index(path, recursive=True)
    for shelf in SHELVES:
        if (path / shelf).is_dir() and any((path / shelf).glob('*.md')):
            index(path, shelf)
    return {'tidied': True, 'deduped': deduped, 'leaves_changed': changed,
            'archived': archived, 'skipped': skipped, 'keep_days': keep_days, 'cutoff': cutoff,
            'status': stats(base, session)}


MEMORY_VERBS = ('status', 'files', 'tidy', 'measure', 'write', 'verify', 'ingest')
WORKSPACE_VERBS = ('brief', 'save', 'check', 'archive', 'workspaces', 'map',
                   'new', 'audit', 'quotes', 'viz')


def _as_note(path, text, *, answer=None):
    """Wrap loose chat text in a typed stub, so the fact gate can read it."""
    body = str(text or '').strip() or str(answer or '').strip()
    title = Path(path).stem.replace('-', ' ').replace('_', ' ').capitalize()
    if body.lstrip().startswith('---'):
        return body
    description = next((line.strip('# ').strip() for line in body.splitlines() if line.strip()), title)
    return (f'---\ntype: note\ndescription: {description[:120]}\nstatus: stub\n---\n\n'
            f'# {title}\n\n{body}\n')


def _write_verb(base, session, rest, answer):
    """`/icm write <path> :: <markdown>` - the model-side gate, from chat."""
    import icm_write
    path, marker, inline = str(rest or '').partition('::')
    path = path.strip()
    if not path:
        return ('Name where it goes and separate the text with `::`: '
                '`/icm write topics/acme.md :: - Renewal runs to 2027-06-30 [source: notes.md]`')
    init(base, session)
    content = _as_note(path, inline if marker else '', answer=answer)
    result = icm_write.write(session_root(base, session), path, content)
    if not result.get('ok'):
        return result['message']
    lines = [result['message']]
    if result['status'] == 'stub' and not result['problems'] and not result['rejects']:
        lines.append('It is a stub: add a cited quote or `[source: path]` and set '
                     '`status: verified` to promote it.')
    elif result['problems']:
        lines.append('Fix these to promote it from stub to verified: '
                     + '; '.join(result['problems'][:4]))
    lines.append('`/icm verify` re-checks every note; `/icm files` lists the leaves.')
    return '\n'.join(lines)


def _verify_verb(base, session, rest):
    import icm_write
    target = session_root(base, session)
    label = 'session memory'
    if rest:
        folder = workspace_base(base)
        slug_name = re.sub(r'[^a-z0-9]+', '-', rest.casefold()).strip('-')
        candidate = folder / slug_name if slug_name else folder
        if slug_name and candidate.is_dir():
            target, label = candidate, f'workspace `{candidate.name}`'
        else:
            return f'No workspace named {rest!r}; `/icm workspaces` lists them.'
    if not target.is_dir():
        return 'No context memory yet for this workspace. It fills as you chat.'
    report = icm_write.verify(target)
    lines = [f'{label}: {report["notes"]} typed note(s) - {report["verified"]} verified, '
             f'{report["stub"]} stub, {report["active"]} in use, {report["stale"]} stale.']
    if report['demoted']:
        lines.append('Demoted to stale:')
        lines += [f'- {row["path"]}: {row["reason"]}' for row in report['demoted'][:5]]
    if report['problems']:
        lines.append('Open problems:')
        lines += [f'- {problem}' for problem in report['problems'][:5]]
    if not report['problems'] and not report['demoted']:
        lines.append('Every citation resolves and every quote is where it says it is.')
    return '\n'.join(lines)


def _ingest_verb(base, session, rest, paths):
    """`/icm ingest [sources] [into <workspace>] [plan]` - databases into files."""
    import icm_ingest
    if not paths:
        return ('Importing needs the dashboard or the chat, which know where the '
                'databases live. Run `/icm ingest` from a chat session.')
    tokens = str(rest or '').split()
    dry = any(token.casefold() in ('plan', 'dry', 'dry-run') for token in tokens)
    tokens = [token for token in tokens if token.casefold() not in ('plan', 'dry', 'dry-run')]
    workspace = None
    if 'into' in [token.casefold() for token in tokens]:
        at = [token.casefold() for token in tokens].index('into')
        name = ' '.join(tokens[at + 1:]).strip()
        tokens = tokens[:at]
        if not name:
            return 'Name the workspace after `into`: `/icm ingest notes into clients`.'
        folder = workspace_base(base)
        slug_name = re.sub(r'[^a-z0-9]+', '-', name.casefold()).strip('-')
        # An empty slug would name the folder that holds every workspace.
        workspace = folder / slug_name if slug_name else folder / '.none'
        if not slug_name or not workspace.is_dir():
            return f'No workspace named {name!r}. `/icm new <form> <name>` builds one first.'
    available = icm_ingest.available(paths)
    chosen = None
    if tokens and tokens[0].casefold() not in ('all', '*'):
        chosen = [token.casefold() for token in re.split(r'[,\s]+', tokens[0]) if token]
        unknown = [name for name in chosen if name not in icm_ingest.SOURCES]
        if unknown:
            return ('Unknown source ' + ', '.join(unknown) + '. Use one of: '
                    + ', '.join(icm_ingest.SOURCES) + ' (or `all`).')
    if not any(available.get(name) for name in (chosen or available)):
        return ('No rows to import yet. Saved notes, `/teach` answers, work items, chat '
                'turns, installed packs and indexed documents all count.')
    target = workspace if workspace else session_root(base, session)
    if not workspace:
        init(base, session)
    if chosen is not None and not chosen:
        return 'Name at least one source, for example `/icm ingest notes`.'
    report = icm_ingest.apply(paths, session, sources=chosen if chosen is not None else icm_ingest.SOURCES,
                              workspace=target, dry_run=dry)
    text = icm_ingest.summary(report)
    if dry:
        sample = report.get('plan', [])[:6]
        if sample:
            text += '\nWould write: ' + ', '.join(f'`{row["path"]}`' for row in sample)
        return text
    text += '\n`/icm verify` checks what was imported; `/icm quotes <workspace>` checks a bundle.'
    return text


def _cap(text, limit):
    text = str(text or '').strip()
    return text if len(text) <= limit else text[:limit].rsplit('\n', 1)[0] + f'\n[... {len(text) - limit} more characters]'


def _memory_verb(base, session, verb, *, keep_days=None):
    summary = stats(base, session)
    if not summary['initialized']:
        return 'No context memory yet for this workspace. It fills as you chat.'
    if verb == 'files':
        lines = [f'{len(summary["leaves"])} note file(s), {summary["files"]} files, '
                 f'{summary["bytes"]} bytes:']
        for rel in summary['leaves'][:40]:
            try:
                body = (session_root(base, session) / rel).read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            notes = sum(1 for row in body.splitlines() if row.startswith('- '))
            lines.append(f'- {rel} ({len(body)} chars, {notes} note{"s" if notes != 1 else ""})')
        if len(summary['leaves']) > 40:
            lines.append(f'... and {len(summary["leaves"]) - 40} more')
        return '\n'.join(lines)
    if verb == 'measure':
        result = measure(base, session, '', budget_chars=1200)
        if not result.get('measured'):
            return 'No context memory yet for this workspace. It fills as you chat.'
        lines = [f'Memory: {result["files"]} note file(s), {result["workspace_chars"]} characters '
                 f'(about {result["workspace_tokens"]} tokens) in total.',
                 f'A typical request reads {result["read_chars"]} characters '
                 f'(about {result["read_tokens"]} tokens): {result["saved_pct"]}% below the whole memory.']
        if result.get('files_read'):
            lines.append('Read: ' + ', '.join(result['files_read']))
        lines.append('Ask `/icm measure <question>` to measure a real question.')
        return '\n'.join(lines)
    if verb == 'tidy':
        result = consolidate(base, session, keep_days=keep_days or 90)
        if not result.get('tidied'):
            return 'No context memory yet for this workspace. It fills as you chat.'
        lines = [f'Tidied: {result["deduped"]} duplicate note(s) collapsed in '
                 f'{len(result["leaves_changed"])} file(s), {len(result["archived"])} old daily '
                 f'digest(s) moved to `_archive/sessions/`.']
        if result['archived']:
            lines.append('Archived: ' + ', '.join(result['archived'][:5]))
        lines.append(f'Daily digests kept from {result["cutoff"]} onward; walk test: '
                     f'{"pass" if result["status"]["walk"]["ok"] else "fail"}.')
        return '\n'.join(lines)
    walk = summary['walk']
    lines = [f'{summary["turns_filed"]} turns filed, {summary["files"]} files, '
             f'{summary["bytes"]} bytes, walk test: {"pass" if walk["ok"] else "fail"}.']
    if summary['leaves']:
        lines.append('Leaves: ' + ', '.join(summary['leaves'][:12]))
    if walk['problems']:
        lines.append('First problem: ' + walk['problems'][0])
    lines.append('Use `/icm <question>` to search these leaves, `/icm files`, `/icm tidy`, '
                 '`/icm ingest` to import the databases, `/icm write <path> :: <text>`, '
                 '`/icm verify`, `/icm workspaces`, `/icm brief <name>`, or edit them in the dashboard.')
    return '\n'.join(lines)


def _workspace_verb(base, verb, rest, answer):
    import icm_forms
    import icm_workspace
    folder = workspace_base(base)
    if verb == 'new':
        return _new_workspace(folder, rest)
    if verb == 'workspaces':
        entries = sorted(p for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []
        if not entries:
            return ('No stage workspaces yet. Create one under Context memory in the dashboard, '
                    'then `/icm brief <name>` starts a run.')
        lines = [f'{len(entries)} stage workspace(s) in `{folder}`:']
        for entry in entries[:20]:
            form = icm_forms.detect_form(entry)
            walk = icm_core.walk_test(entry)
            detail = ''
            if form == 'pipeline':
                state = icm_core.status(entry)
                detail = (f', {len(state["stages"])} stage(s), current '
                          f'{state["current"] or "not started"}, verdict {state["verdict"] or "none"}')
            lines.append(f'- {entry.name} ({form}{detail}), walk test '
                         f'{"pass" if walk["ok"] else "fail"}')
        return '\n'.join(lines)
    if verb == 'map':
        root = Path(__file__).resolve().parent
        try:
            target = (root / safe_relative(rest or '.')).resolve()
        except ValueError as error:
            return f'Cannot map that path: {error}'
        if target != root and not str(target).startswith(str(root) + os.sep):
            return 'Only folders inside the Grove installation can be mapped.'
        if not target.is_dir():
            return 'That folder does not exist.'
        return _cap(icm_workspace.system_map(target)['text'], 5000)
    if verb == 'check':
        parts = rest.split(None, 1)
        name = parts[0] if parts else ''
        body = parts[1].strip() if len(parts) > 1 else 'pass'
    else:
        name, _sep, body = rest.partition('::')
        name, body = name.strip(), body.strip()
    if not name:
        return f'Name a workspace: `/icm {verb} <workspace>`.'
    path = icm_workspace.workspace_path(folder, name)
    if not path.is_dir():
        known = sorted(p.name for p in folder.iterdir() if p.is_dir())[:8] if folder.is_dir() else []
        return (f'No stage workspace named {name!r}.' +
                (f' Known: {", ".join(known)}.' if known else ''))
    if verb == 'audit':
        report = icm_forms.forms_report(path)
        lines = [f'{path.name}: {report["form"]} form, walk test '
                 f'{"pass" if report["walk"]["ok"] else "fail"}, structure '
                 f'{"pass" if report["checks"]["ok"] else "fail"}.']
        problems = list(report['walk']['problems']) + list(report['checks']['problems'])
        lines += [f'- {problem}' for problem in problems[:12]] or ['- no problems found']
        try:
            if report['form'] == 'pipeline':
                lines += ['', icm_workspace.diagram(path)]
        except (OSError, ValueError):
            pass
        return '\n'.join(lines)
    if verb == 'quotes':
        import icm_quotes
        result = icm_quotes.check(path)
        lines = [f'{result["notes"]} notes, {result["quotes"]} quotes checked, '
                 f'{len(result["cuts"])} with cuts.']
        if result['warnings']:
            lines.append(f'{len(result["warnings"])} warning(s):')
            lines += [f'- {warning}' for warning in result['warnings'][:8]]
        if result['problems']:
            lines.append(f'{len(result["problems"])} problem(s):')
            lines += [f'- {problem}' for problem in result['problems'][:10]]
            return '\n'.join(lines)
        lines.append('OK: every quote matches its source.')
        return '\n'.join(lines)
    if verb == 'viz':
        import icm_viz
        report = icm_forms.forms_report(path)
        written = icm_viz.write(path, report=report)
        return (f'Wrote `{written["path"]}` ({written["chars"]} characters, no network): '
                f'open it from the dashboard panel with **Open map**.')
    if verb == 'brief':
        brief = icm_workspace.brief(path, budget_chars=6000)
        return _cap(brief['text'], 6000)
    if verb == 'save':
        text = body or str(answer or '')
        if not text.strip():
            return ('Nothing to save. Ask Grove for the stage output first and then '
                    f'`/icm save {name}`, or send `/icm save {name} :: <markdown>`.')
        saved = icm_workspace.save_output(path, text)
        return (f'Saved {saved["chars"]} characters to `{saved["path"]}`. '
                f'Stage {saved["stage"]} now has output; next is the check contract, then '
                f'`/icm check {name} pass` or `/icm check {name} fail: <why>`.')
    if verb == 'check':
        try:
            result = icm_workspace.check(path, body)
        except ValueError as error:
            return f'Cannot record that verdict: {error}'
        return (f'Recorded `{result["verdict"]}` in {result["stage"]}. '
                f'Next: `/icm archive {name}` closes the run, or go back to the stage the check names.')
    if verb == 'archive':
        result = icm_workspace.archive(path)
        return (f'Archived {len(result["moved"])} file(s) to `{result["archive"]}`. '
                f'Stage outputs are empty again; `/icm brief {name}` starts the next run.')
    return f'Unknown workspace action: {verb}'


def _new_workspace(folder, rest):
    import icm_forms
    tokens = str(rest or '').split()
    if not tokens:
        return ('Name the form and the workspace: `/icm new <form> <name> [stage,stage]`. '
                'Forms: ' + ', '.join(icm_forms.FORMS))
    form = tokens[0].casefold()
    if form not in icm_forms.FORMS:
        return ('Unknown form ' + repr(tokens[0]) + '. Forms: ' + ', '.join(icm_forms.FORMS))
    remainder = ' '.join(tokens[1:]).strip()
    stages = None
    if remainder.endswith(']') and '[' in remainder:
        remainder, _, raw = remainder.rpartition('[')
        stages = [part.strip() for part in raw.rstrip(']').split(',') if part.strip()] or None
        if stages:
            stages = [re.sub(r'\s+', '-', stage.casefold()) for stage in stages]
    name = remainder.strip()
    if not name:
        return f'Name the workspace: `/icm new {form} <name>`.'
    built = icm_forms.build_form(folder, name, form, stages=stages)
    next_step = {'pipeline': '`/icm brief <name>` starts the first stage',
                 'library': 'copy `_templates/record/` into `records/<slug>/`',
                 'bundle': 'put raw sources in `sources/raw/`, then `/icm quotes <name>`',
                 'context-map': 'copy `_templates/team.md` into `teams/<slug>/team.md`',
                 'system-map': 'copy `_templates/object.md` for each noun you map'}[form]
    return (f'Built {built["form"]} workspace `{Path(built["path"]).name}` '
            f'({len(built["files"])} files, walk test pass) in `{folder}`. Next: {next_step}.')


def command(base, session, text, *, answer=None, keep_days=None, paths=None):
    """Handle Grove's `/icm` command with deterministic, grounded output."""
    parts = str(text or '').strip().split(None, 2)
    verb = parts[1].strip() if len(parts) > 1 else ''
    rest = parts[2].strip() if len(parts) > 2 else ''
    lowered = verb.casefold()
    if lowered == 'measure' and rest:
        result = measure(base, session, rest, budget_chars=1200)
        if not result.get('measured'):
            return 'ICM memory', 'No context memory yet for this workspace. It fills as you chat.'
        return 'ICM memory', (
            f'Question: {_clean(rest, 200)}\n'
            f'Read {result["read_chars"]} characters (about {result["read_tokens"]} tokens) from '
            f'{len(result["files_read"])} file(s); {result["saved_pct"]}% below the whole memory '
            f'({result["workspace_chars"]} characters, {result["files"]} files).\n'
            f'Files: ' + (', '.join(result['files_read']) or 'none'))
    if lowered == 'write':
        return 'ICM memory', _write_verb(base, session, rest, answer)
    if lowered == 'verify':
        return 'ICM memory', _verify_verb(base, session, rest)
    if lowered == 'ingest':
        return 'ICM memory', _ingest_verb(base, session, rest, paths)
    if lowered == 'run':
        return 'ICM workspace', 'Name a workspace to run: `/icm run <workspace>` (Grove runs the stage on the selected model with no chat history).'
    if lowered in MEMORY_VERBS:
        return 'ICM memory', _memory_verb(base, session, lowered, keep_days=keep_days)
    if lowered in WORKSPACE_VERBS:
        return 'ICM workspace', _workspace_verb(base, lowered, rest, answer)
    query = (verb + ' ' + rest).strip()
    summary = stats(base, session)
    if not summary['initialized'] or not query:
        if not summary['initialized']:
            return 'ICM memory', 'No context memory yet for this workspace. It fills as you chat.'
        return 'ICM memory', _memory_verb(base, session, 'status')
    result = retrieve(base, session, query, budget_chars=2000)
    terms = _terms(query)
    hits = []
    for rel in result['sources']:
        try:
            text_body = (session_root(base, session) / rel).read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        meta, _body = frontmatter(text_body)
        stamp = str(meta.get('date', '') or '')[:10]
        for line in text_body.splitlines():
            if line.startswith(('-', '|')) and (not terms or any(t in line.casefold() for t in terms)):
                hits.append(f'{rel}' + (f' ({stamp})' if stamp else '') + f': {line.strip()[:200]}')
                if len(hits) >= 12:
                    break
        if len(hits) >= 12:
            break
    if not hits:
        return 'ICM memory', 'No matching notes in this workspace\'s context memory.'
    return 'ICM memory', '\n'.join(hits)


def clear(base, session):
    """Remove one session's memory directory (called by /clear)."""
    import shutil
    sessions = Path(base) / 'sessions'
    target = sessions / slug(session)
    resolved = os.path.realpath(target)
    if os.path.realpath(sessions) != os.path.dirname(resolved) or not resolved.startswith(os.path.realpath(base) + os.sep):
        raise ValueError('Refusing to clear outside the memory root.')
    if target.is_dir():
        shutil.rmtree(target)
    return {'cleared': True, 'session': slug(session)}
