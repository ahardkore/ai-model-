"""Fill ICM workspaces with the databases Grove already has.

The ICM repos ship two halves: `lme/ingest.py` turns a conversation history
into a file tree, and `lme/tools_write.py` lets an agent keep building it.
Grove has neither conversations on disk nor an empty tree: it has three small
SQLite stores, written every day, that no ICM file ever sees.

    assistant.db   turns, facts, notes, preferences, work   (one chat session each)
    packs.db       packs and their facts (subject, relation, value, ref)
    knowledge.db   the FTS document index Grove reads from (docs: source, body)

This module copies rows out of them into ICM-shaped markdown, so the memory
stops being scaffolding and starts holding what the owner already told Grove.
Two rules keep it honest:

- **the row is the source**. Every import copies the row, cites where it came
  from (`source: assistant.db#notes/acme`), and compares file contents on the
  next run, so a changed row updates the card and an unchanged one is left
  alone.
- **the form decides the shape**. A record library gets `records/` cards, a
  knowledge bundle gets `sources/raw/` plus `concepts/` quoting it, session
  memory gets leaves beside the chat notes, and a pipeline gets `input/`.
  Forms with no natural shelf are refused rather than filled with noise.

Standard library only (`sqlite3` is opened read-only and never created).
Attribution: RinDig/cost-of-remembering `lme/ingest.py` (MIT); card shapes from
RinDig/icm-architect `assets/templates/*` (MIT).
"""
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import icm_core
import icm_forms
import icm_memory

SOURCES = ('notes', 'preferences', 'facts', 'work', 'turns', 'packs', 'documents')
SOURCE_LABELS = {
    'notes': 'Saved notes',
    'preferences': 'Preferences',
    'facts': 'Taught answers (/teach)',
    'work': 'Work items',
    'turns': 'Chat turns',
    'packs': 'Installed knowledge packs',
    'documents': 'Indexed documents',
}
CHAT_SOURCES = ('notes', 'preferences', 'facts', 'work', 'turns')
MAX_ROWS = 120
MAX_IMPORT_CHARS = 60000
MAX_ENTRIES = 600


def paths_from(cfg, chat_db=None):
    """The database paths Grove knows about, in one dict."""
    cfg = cfg if isinstance(cfg, dict) else {}
    return {'chat': str(chat_db) if chat_db else None,
            'packs': str(cfg.get('packs_db') or 'packs.db'),
            'documents': str(cfg.get('index') or 'knowledge.db'),
            'library': str(cfg.get('studio_index') or '') or None}


def _connect(path):
    """Open a database read-only; never create one, never migrate one."""
    if not path:
        return None
    try:
        resolved = Path(path).expanduser()
        if not resolved.is_file():
            return None
        return sqlite3.connect(f'file:{resolved.as_posix()}?mode=ro', uri=True, timeout=2)
    except (sqlite3.Error, OSError, ValueError):
        return None


def _tables(db):
    try:
        return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        return set()


def _rows(db, table, sql, params=(), limit=MAX_ROWS):
    if table not in _tables(db):
        return []
    try:
        return list(db.execute(sql, params).fetchmany(limit))
    except (sqlite3.Error, ValueError):
        return []


def _count(db, table):
    if table not in _tables(db):
        return 0
    try:
        return int(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0])
    except (sqlite3.Error, TypeError):
        return 0


def available(paths):
    """Which sources can be read right now, with row counts."""
    found = {}
    db = _connect(paths.get('chat'))
    if db:
        for name in CHAT_SOURCES:
            found[name] = _count(db, name)
        db.close()
    db = _connect(paths.get('packs'))
    if db:
        found['packs'] = _count(db, 'facts')
        db.close()
    for key in ('documents', 'library'):
        db = _connect(paths.get(key))
        if db:
            found['documents'] = max(found.get('documents', 0), _count(db, 'docs'))
            db.close()
    return found


def _slug(text, limit=48):
    clean = re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-')
    return clean[:limit] or 'imported'


def _clean(text, limit=400):
    return ' '.join(str(text or '').split())[:limit]


def _stamp(when=None):
    moment = datetime.fromtimestamp(when, timezone.utc) if when else datetime.now(timezone.utc)
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def _frontmatter(meta, body):
    head = '\n'.join(f'{key}: {value}' for key, value in meta.items())
    return f'---\n{head}\n---\n\n{body.rstrip()}\n'


def _read_rows(paths, session, sources, limit=MAX_ROWS):
    """Read the chosen rows once, normalised to ``{'title', 'body', ...}``."""
    wanted, rows = set(sources), {}
    db = _connect(paths.get('chat')) if wanted & set(CHAT_SOURCES) else None
    if db:
        if 'notes' in wanted:
            rows['notes'] = [{'title': _clean(title, 120), 'body': str(body or '')}
                             for title, body in _rows(
                                 db, 'notes',
                                 'SELECT title, body FROM notes WHERE session=? ORDER BY title',
                                 (session,), limit)]
        if 'preferences' in wanted:
            rows['preferences'] = [{'title': _clean(title, 120), 'body': str(body or '')}
                                   for title, body in _rows(
                                       db, 'preferences',
                                       'SELECT title, body FROM preferences WHERE session=? ORDER BY title',
                                       (session,), limit)]
        if 'facts' in wanted:
            rows['facts'] = [{'title': _clean(question, 200), 'body': str(answer or '')}
                             for question, answer in _rows(
                                 db, 'facts',
                                 'SELECT question, answer FROM facts WHERE session=? ORDER BY question',
                                 (session,), limit)]
        if 'work' in wanted:
            rows['work'] = [{'title': _clean(body, 80), 'body': str(body or ''),
                             'due': _clean(due, 40) or 'unscheduled'}
                            for body, due in _rows(
                                db, 'work',
                                'SELECT body, due FROM work WHERE session=? AND done=0 ORDER BY due, id',
                                (session,), limit)]
        if 'turns' in wanted:
            rows['turns'] = [{'title': f'Turn {int(row_id)}',
                              'body': f'Q: {_clean(question, 200)}\nA: {str(answer or "")[:600]}',
                              'id': int(row_id)}
                             for row_id, question, answer in _rows(
                                 db, 'turns',
                                 'SELECT id, question, answer FROM turns WHERE session=? ORDER BY id DESC',
                                 (session,), limit)][::-1]
        db.close()
    if 'packs' in wanted:
        db = _connect(paths.get('packs'))
        if db:
            packs = [{'name': str(name), 'title': _clean(title, 120), 'source': _clean(source, 160),
                      'license': _clean(license, 40), 'version': _clean(version, 20)}
                     for name, title, source, license, version in _rows(
                         db, 'packs',
                         'SELECT name, title, source, license, version FROM packs ORDER BY name', (), 40)]
            facts = {}
            for pack, subject, relation, value, ref in _rows(
                    db, 'facts',
                    'SELECT pack, subject, relation, value, ref FROM facts ORDER BY pack, subject, relation',
                    (), limit * 8):
                facts.setdefault(pack, []).append(
                    {'subject': str(subject), 'relation': str(relation),
                     'value': str(value), 'ref': str(ref or '')})
            rows['packs'] = [dict(pack, facts=facts[pack['name']])
                             for pack in packs if pack['name'] in facts]
            db.close()
    if 'documents' in wanted:
        for key in ('documents', 'library'):
            db = _connect(paths.get(key))
            if not db:
                continue
            docs = [{'source': str(source), 'body': str(body or '')}
                    for source, body in _rows(db, 'docs', 'SELECT source, body FROM docs ORDER BY source',
                                              (), limit)]
            db.close()
            if docs:
                rows['documents'] = docs
                break
    return rows


def _record_card(row, *, when):
    """A record card in the shape `_templates/record/` defines."""
    lines = ['## Where it stands', '',
             '- Status: active',
             '- Owner: the person this memory belongs to',
             f'- Since: {when[:10]}', '',
             '## What it holds', '']
    body = [line.strip() for line in str(row.get('body') or '').splitlines() if line.strip()]
    lines += [f'- {_clean(line, 400)}' for line in body] or ['- (the row was empty when it was imported)']
    lines += ['', '## History', '', '| Date | Change |', '|---|---|',
              f'| {when[:10]} | imported from the session database |']
    return '\n'.join(lines)


def _group_source(source, data, origin):
    """One verbatim file per source group, for bundle and pipeline targets."""
    title = f'{SOURCE_LABELS[source]} ({Path(origin.split("#")[0]).name})'
    lines = [f'# {title}', '',
             f'Copied from `{origin}` on import. Lines are verbatim, so a note may quote them.',
             '']
    for row in data:
        if source == 'work':
            lines.append(f'- {row["due"]}: {_clean(row["body"], 300)}')
        elif source == 'turns':
            lines.append(f'- Turn {row["id"]}: {_clean(row["body"], 400)}')
        elif source == 'facts':
            lines.append(f'- {row["title"]}: {_clean(row["body"], 300)}')
        else:
            lines.append(f'- {row["title"]}: {_clean(row["body"], 300)}')
    return title, '\n'.join(lines)


def _bundle_source(pack, when):
    lines = [f'# {pack["title"]} ({pack["name"]})', '',
             f'Pack `{pack["name"]}`, version {pack["version"]}, {pack["license"]}, from {pack["source"]}.',
             f'Exported {when}. Quote a value as `("value" ({pack["name"]}))`.', '',
             '## Facts', '']
    for fact in pack['facts']:
        lines.append(f'- {fact["subject"]} — {fact["relation"]}: {fact["value"]}'
                     + (f' (ref: {fact["ref"]})' if fact['ref'] else ''))
    return '\n'.join(lines)


def _concept_card(subject, facts, pack, when):
    quotes, rows = [], []
    for fact in facts[:12]:
        value = _clean(fact['value'], 300)
        if value and '"' not in value:
            quotes.append(f'- "{value}" ({pack["name"]})')
        rows.append(f'- {fact["relation"]}: {value}'
                    + (f' (ref: {fact["ref"]})' if fact['ref'] else ''))
    body = [f'# {subject}', '',
            f'Imported from pack `{pack["name"]}` on {when[:10]}. The quotes are copied from '
            f'`sources/raw/{pack["name"]}.md`; nothing here is paraphrased.', '']
    if quotes:
        body += ['## In their words', '', *quotes, '']
    body += ['## What the pack says', '', *rows, '',
             '## Related', '', f'- [source](../sources/raw/{pack["name"]}.md), {pack["title"]}']
    return '\n'.join(body)


def _doc_card(doc, key, when):
    return '\n'.join([
        f'# {Path(doc["source"]).stem}', '',
        f'**File:** `{doc["source"]}`. Copy in `sources/raw/{key}.md` (written by the same import).',
        f'**How to cite:** `({key})`.', '',
        f'Imported {when[:10]} from the document index; the raw copy is verbatim, so quotes can be checked.',
        '', '## Parts', '', '| Position | What it covers | Concept |', '|---|---|---|',
        '| (whole document) | imported as one source | (none yet) |', '',
        '## Gaps', '', '- The index stores text only; page and timestamp positions are not in it.'])


def _memory_lines(source, rows, origin):
    """Bullets for session memory: cited, short, one row each."""
    lines = []
    if source == 'packs':
        for pack in rows:
            for fact in pack['facts'][:8]:
                lines.append(f'- Pack `{pack["name"]}`: {fact["subject"]} — {fact["relation"]}: '
                             f'{_clean(fact["value"], 160)} [source: {origin}]')
        return lines
    if source == 'documents':
        for doc in rows:
            lines.append(f'- Doc {Path(doc["source"]).name}: {_clean(doc["body"], 200)} '
                         f'[source: {origin}/{doc["source"]}]')
        return lines
    for row in rows:
        if source == 'work':
            lines.append(f'- Open work ({row["due"]}): {_clean(row["body"], 240)} [source: {origin}]')
        elif source == 'turns':
            lines.append(f'- Turn {row["id"]}: {_clean(row["body"], 260)} [source: {origin}/{row["id"]}]')
        elif source == 'facts':
            lines.append(f'- Taught: {row["title"]} -> {_clean(row["body"], 240)} [source: {origin}]')
        else:
            lines.append(f'- {source.capitalize()[:-1]}: {row["title"]} — {_clean(row["body"], 240)} '
                         f'[source: {origin}/{row["title"]}]')
    return lines


MEMORY_LEAVES = {'notes': 'topics/notes.md', 'preferences': 'topics/preferences.md',
                 'facts': 'topics/facts.md', 'work': 'topics/work.md',
                 'turns': 'events/timeline.md', 'packs': 'topics/packs.md',
                 'documents': 'topics/documents.md'}


def _form_of(workspace):
    """A session memory folder is not a workspace; do not guess a form for it."""
    workspace = Path(workspace)
    if (workspace / '_meta.json').is_file() or workspace.parent.name == 'sessions':
        return 'memory'
    return icm_forms.detect_form(workspace) if workspace.is_dir() else 'library'


def _target(workspace, form):
    if workspace is None or form == 'memory':
        return {'kind': 'memory', 'root': Path(workspace), 'form': 'memory'}
    folder = {'library': 'records', 'pipeline': 'input'}.get(form)
    if form == 'bundle':
        return {'kind': 'bundle', 'root': Path(workspace), 'form': form}
    if folder:
        return {'kind': form, 'root': Path(workspace), 'form': form, 'folder': folder}
    return {'kind': 'unsupported', 'root': Path(workspace), 'form': form}


def plan(paths, session='', *, sources=SOURCES, limit=MAX_ROWS, workspace=None, form=None, when=None):
    """Work out what an import would write, without touching disk."""
    chosen = [name for name in (sources or SOURCES) if name in SOURCES]
    when = _stamp(when)
    if workspace is None:
        raise ValueError('Name the folder to import into: session memory or a workspace.')
    if form is None:
        form = _form_of(Path(workspace))
    target = _target(workspace, form)
    if target['kind'] == 'unsupported':
        raise ValueError(f'A {form} workspace has no shelf for imported rows: use a library '
                         '(records/), a bundle (sources/ + concepts/), a pipeline (input/) or session memory.')
    rows = _read_rows(paths, session, chosen, limit=limit)
    origins = {'notes': paths.get('chat'), 'preferences': paths.get('chat'), 'facts': paths.get('chat'),
               'work': paths.get('chat'), 'turns': paths.get('chat'), 'packs': paths.get('packs'),
               'documents': paths.get('documents') or paths.get('library')}
    entries = []
    for source in chosen:
        data = rows.get(source) or []
        if not data:
            continue
        origin = f'{Path(origins.get(source) or source).name}#{source}'
        if target['kind'] == 'memory':
            entries.append({'source': source, 'path': MEMORY_LEAVES[source], 'mode': 'lines',
                            'lines': _memory_lines(source, data, origin)})
            continue
        if source in CHAT_SOURCES:
            title, body = _group_source(source, data, origin)
            name = _slug(f'{source}-{Path(origins.get(source) or source).stem}')
            if target['kind'] == 'library':
                for row in data:
                    meta = {'type': 'record', 'status': 'active', 'description': row['title'],
                            'source': f'{origins.get(source)}#{source}/{_slug(row["title"])}',
                            'imported': when}
                    entries.append({'source': source, 'path': f'records/{_slug(row["title"])}.md',
                                    'mode': 'file', 'content': _frontmatter(meta, _record_card(row, when=when))})
            else:
                folder = 'sources/raw' if target['kind'] == 'bundle' else target['folder']
                meta = {'type': 'source', 'description': _clean(title, 120), 'status': 'verbatim',
                        'source': f'{origins.get(source)}#{source}', 'imported': when}
                entries.append({'source': source, 'path': f'{folder}/{name}.md', 'mode': 'file',
                                'content': _frontmatter(meta, body)})
            continue
        if source == 'packs':
            for pack in data:
                key = _slug(pack['name'], 40)
                meta = {'type': 'source', 'description': _clean(pack['title'], 120), 'status': 'verbatim',
                        'source': f'{origins["packs"]}#pack/{pack["name"]}', 'imported': when}
                folder = 'sources/raw' if target['kind'] in ('bundle', 'pipeline') else target['folder']
                entries.append({'source': 'packs', 'path': f'{folder}/{key}.md', 'mode': 'file',
                                'content': _frontmatter(meta, _bundle_source(pack, when))})
                if target['kind'] != 'bundle':
                    continue
                by_subject = {}
                for fact in pack['facts']:
                    by_subject.setdefault(_slug(fact['subject']), []).append(fact)
                for slug, facts in list(by_subject.items())[:60]:
                    meta = {'type': 'concept', 'description': _clean(facts[0]['subject'], 120),
                            'status': 'verified', 'source': f'{origins["packs"]}#pack/{pack["name"]}',
                            'imported': when}
                    entries.append({'source': 'packs', 'path': f'concepts/{slug}.md', 'mode': 'file',
                                    'content': _frontmatter(meta,
                                                            _concept_card(facts[0]['subject'], facts, pack, when))})
            continue
        if source == 'documents':
            for doc in data:
                key = _slug(Path(doc['source']).stem, 48)
                raw = doc['body'][:MAX_IMPORT_CHARS] or '(the index held no text for this document)'
                folder = 'sources/raw' if target['kind'] == 'bundle' else target['folder']
                meta = {'type': 'source', 'description': _clean(Path(doc['source']).name, 120),
                        'status': 'verbatim', 'source': f'{origins["documents"]}#docs/{doc["source"]}',
                        'imported': when}
                entries.append({'source': 'documents', 'path': f'{folder}/{key}.md', 'mode': 'file',
                                'content': _frontmatter(meta, f'# {Path(doc["source"]).stem}\n\n{raw}')})
                if target['kind'] != 'bundle':
                    continue
                meta = {'type': 'source', 'description': _clean(Path(doc['source']).name, 120),
                        'status': 'verified', 'source': f'{origins["documents"]}#docs/{doc["source"]}',
                        'imported': when}
                entries.append({'source': 'documents', 'path': f'sources/{key}.md', 'mode': 'file',
                                'content': _frontmatter(meta, _doc_card(doc, key, when))})
    return {'form': target['form'], 'target': str(target['root']), 'when': when,
            'entries': entries[:MAX_ENTRIES], 'sources': chosen,
            'counts': {source: len(rows.get(source) or []) for source in chosen}}


def _existing(path):
    try:
        return Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''


def apply(paths, session='', *, sources=SOURCES, limit=MAX_ROWS, workspace=None, form=None,
          when=None, dry_run=False):
    """Write the planned import. Idempotent: unchanged rows are left alone."""
    result = plan(paths, session, sources=sources, limit=limit, workspace=workspace, form=form, when=when)
    root = Path(result['target'])
    report = {'form': result['form'], 'root': str(root), 'dry_run': bool(dry_run),
              'written': [], 'updated': [], 'unchanged': 0, 'skipped': [],
              'sources': result['counts'], 'when': result['when']}
    if result['form'] != 'memory' and not root.is_dir():
        raise ValueError('That workspace folder does not exist.')
    if dry_run:
        report['plan'] = [{'source': entry['source'], 'path': entry['path']} for entry in result['entries']]
        report['planned'] = len(result['entries'])
        return report
    if result['form'] == 'memory':
        # The session memory owns its own catalogs; init() is idempotent.
        icm_memory.init(root.parent.parent, session or root.name)
    workspace_api = icm_core.Workspace(root)
    for entry in result['entries']:
        path = root / entry['path']
        before = _existing(path)
        content = ('\n'.join(entry['lines']) + '\n') if entry['mode'] == 'lines' else entry['content']
        if len(content.encode('utf-8')) > MAX_IMPORT_CHARS:
            report['skipped'].append({'path': entry['path'], 'reason': 'more than 60 KiB of rows'})
            continue
        if entry['mode'] == 'lines':
            if before:
                fresh = [line for line in entry['lines'] if line.strip() and line.strip() not in before]
                if not fresh:
                    report['unchanged'] += 1
                    continue
                result_line = workspace_api.write_file(entry['path'], before.rstrip('\n') + '\n'
                                                       + '\n'.join(fresh) + '\n')
                if result_line.startswith(('Error:', 'No such')):
                    report['skipped'].append({'path': entry['path'], 'reason': result_line})
                else:
                    report['updated'].append(entry['path'])
            else:
                title = Path(entry['path']).stem.replace('-', ' ').capitalize()
                header = (f'---\ntype: note\ntitle: {title}\ndate: {result["when"][:10]}\n'
                          f'status: active\nimported: {result["when"]}\n---\n\n'
                          f'# {title}\n\nImported from this workspace\'s databases. Every line names its row.\n\n')
                workspace_api.write_file(entry['path'], header + content)
                report['written'].append(entry['path'])
            continue
        if before == entry['content']:
            report['unchanged'] += 1
            continue
        written = workspace_api.write_file(entry['path'], entry['content'])
        if written.startswith(('Error:', 'No such')):
            report['skipped'].append({'path': entry['path'], 'reason': written})
            continue
        (report['updated'] if before else report['written']).append(entry['path'])
    try:
        icm_core.index(root, recursive=True)
    except (OSError, ValueError):
        pass
    report['totals'] = {'written': len(report['written']), 'updated': len(report['updated']),
                        'unchanged': report['unchanged'], 'skipped': len(report['skipped'])}
    return report


def summary(report):
    """One-paragraph, chat-sized rendering of an import report."""
    totals = report.get('totals') or {'written': len(report.get('written', [])),
                                      'updated': len(report.get('updated', [])),
                                      'unchanged': report.get('unchanged', 0),
                                      'skipped': len(report.get('skipped', []))}
    if report.get('dry_run'):
        return (f'Plan: {report.get("planned", 0)} file(s) into `{report["root"]}` '
                f'({report["form"]}). Nothing written yet.')
    parts = [f'Imported into `{report["root"]}` ({report["form"]}): {totals["written"]} new, '
             f'{totals["updated"]} updated, {totals["unchanged"]} unchanged']
    if totals['skipped']:
        parts.append(f'{totals["skipped"]} skipped')
    line = ', '.join(parts) + '.'
    rows = {name: count for name, count in (report.get('sources') or {}).items() if count}
    if rows:
        line += ' Rows read: ' + ', '.join(f'{name} {count}' for name, count in rows.items()) + '.'
    if report.get('written'):
        line += ' New: ' + ', '.join(f'`{path}`' for path in report['written'][:6]) + '.'
    if report.get('skipped'):
        line += ' First skip: ' + report['skipped'][0]['reason']
    return line
