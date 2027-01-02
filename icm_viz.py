"""Offline HTML map for an ICM workspace.

`icm-architect` ships `scripts/viz.py`, which draws `links.py` graphs with
Cytoscape and marked fetched from jsDelivr. A Grove dashboard that must work with
the network cable unplugged cannot load a CDN, so this module renders the same
idea with nothing external: one self-contained HTML file with inline CSS and an
inline SVG node-link graph, a per-form summary and the checks that failed.

Nodes are the workspace's markdown notes (catalogs and logs are left out because
they point at everything). Edges are relative links. Colour follows frontmatter
``type``. Layout is a deterministic ring, so the same workspace always draws the
same map and diffs stay readable.
"""
import html
import os
import re
from pathlib import Path

import icm_core

PALETTE = ['#1d4ed8', '#15803d', '#c2410c', '#7e22ce', '#b45309', '#0e7490',
           '#b91c1c', '#0f766e', '#ea580c', '#475569', '#be185d', '#4d7c0f']
CATALOGS = frozenset({'agents.md', 'claude.md', 'gemini.md', 'index.md', '_index.md',
                      'log.md', 'context.md'})
LINK = re.compile(r'\[[^\]]*\]\((<[^>]+>|[^)\s]+)\)')
MAX_NODES = 120
SVG_W, SVG_H = 900, 560


def _notes(root):
    notes = []
    for rel, full in icm_core._iter_files(root):
        if not rel.endswith('.md') or Path(rel).name.lower() in CATALOGS:
            continue
        if rel.startswith(('_templates/', '_archive/')):
            continue
        try:
            text = Path(full).read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        meta, body = icm_core.frontmatter(text)
        title = str(meta.get('title') or '').strip()
        if not title:
            heading = next((line[2:].strip() for line in body.splitlines()
                            if line.startswith('# ')), '')
            title = heading or Path(rel).stem.replace('-', ' ')
        notes.append({'path': rel, 'title': title[:60],
                      'type': str(meta.get('type') or '').strip(),
                      'status': str(meta.get('status') or '').strip(),
                      'body': body})
    return notes


def _edges(notes, root):
    by_name = {}
    for note in notes:
        by_name.setdefault(Path(note['path']).name, []).append(note['path'])
    edges = []
    for note in notes:
        base = os.path.dirname(note['path'])
        for match in LINK.finditer(note['body']):
            target = match.group(1).strip('<>').split('#', 1)[0].split('?', 1)[0]
            if not target or target.startswith(('http://', 'https://', 'mailto:', '#')):
                continue
            cleaned = '/'.join(part for part in target.split('/') if part not in ('', '.'))
            if cleaned.startswith('..'):
                resolved = os.path.normpath(os.path.join(base, cleaned))
            else:
                resolved = cleaned
            if not resolved.endswith('.md'):
                continue
            if resolved.startswith('..'):
                continue
            candidates = by_name.get(Path(resolved).name, [])
            final = resolved if resolved in by_name else (candidates[0] if candidates else None)
            if final and final != note['path'] and (note['path'], final) not in edges:
                edges.append((note['path'], final))
    return edges[:400]


def _layout(notes):
    """Deterministic positions: most-linked nodes first on a spiral ring."""
    count = max(1, len(notes))
    positions = {}
    radius = min(SVG_W, SVG_H) * 0.36
    for index, note in enumerate(notes):
        angle = (2 * 3.141592653589793 * index) / count - 1.5707963267948966
        positions[note['path']] = (SVG_W / 2 + radius * _cos(angle),
                                   SVG_H / 2 + radius * _sin(angle))
    return positions


def _cos(value):
    import math
    return math.cos(value)


def _sin(value):
    import math
    return math.sin(value)


def _graph(notes, edges):
    if not notes:
        return '<p class="empty">No notes yet: build a shelf before drawing a map.</p>'
    positions = _layout(notes)
    degree = {}
    for source, target in edges:
        degree[source] = degree.get(source, 0) + 1
        degree[target] = degree.get(target, 0) + 1
    types = []
    for note in notes:
        if note['type'] and note['type'] not in types:
            types.append(note['type'])
    colors = {name: PALETTE[index % len(PALETTE)] for index, name in enumerate(sorted(types))}
    parts = [f'<svg viewBox="0 0 {SVG_W} {SVG_H}" role="img" '
             f'aria-label="Link graph of {len(notes)} notes and {len(edges)} links">']
    for source, target in edges:
        x1, y1 = positions[source]
        x2, y2 = positions[target]
        parts.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" '
                     'stroke="#cbd5e1" stroke-width="1"/>')
    ordered = sorted(notes, key=lambda note: (-degree.get(note['path'], 0), note['path']))
    for note in ordered:
        x, y = positions[note['path']]
        colour = colors.get(note['type'], '#64748b')
        size = 7 + min(9, degree.get(note['path'], 0))
        label = html.escape(note['title'][:28])
        parts.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{size}" fill="{colour}">'
                     f'<title>{html.escape(note["path"])}</title></circle>')
        parts.append(f'<text x="{x:.0f}" y="{y - size - 4:.0f}" text-anchor="middle" '
                     f'font-size="11" fill="#334155">{label}</text>')
    parts.append('</svg>')
    legend = ' '.join(f'<span class="chip"><i style="background:{colour}"></i>{html.escape(name)}</span>'
                      for name, colour in colors.items()) or '<span class="chip">untyped notes</span>'
    return '\n'.join(parts) + f'<p class="legend">{legend}</p>'


def _summary(root, report=None):
    rows = []
    if (root / 'stages').is_dir():
        state = icm_core.status(root)
        rows.append('<h2>Stages</h2><table><tr><th>Stage</th><th>Outputs</th><th>Verdict</th></tr>')
        for stage in state['stages']:
            verdict = html.escape(stage['verdict'] or '-')
            rows.append(f'<tr><td>{html.escape(stage["stage"])}</td>'
                        f'<td>{len(stage["outputs"])}</td><td>{verdict}</td></tr>')
        rows.append('</table>')
    if (root / 'records').is_dir():
        records = sorted((root / 'records').glob('*/CONTEXT.md'))
        rows.append(f'<h2>Records ({len(records)})</h2><ul>')
        for record in records[:60]:
            meta, _body = icm_core.frontmatter(record.read_text(encoding='utf-8', errors='replace'))
            rows.append(f'<li><code>{html.escape(record.parent.name)}</code> '
                        f'{html.escape(str(meta.get("status", "")))}</li>')
        rows.append('</ul>')
    for shelf in ('concepts', 'plans', 'claims', 'sources'):
        folder = root / shelf
        if folder.is_dir():
            count = len([p for p in folder.glob('*.md') if p.name != '_index.md'])
            rows.append(f'<h2>{shelf.capitalize()} ({count})</h2>')
    if report:
        problems = list(report.get('walk', {}).get('problems') or []) + \
            list(report.get('checks', {}).get('problems') or [])
        rows.append('<h2>Checks</h2>')
        if problems:
            rows.append('<ul class="bad">' + ''.join(f'<li>{html.escape(p)}</li>' for p in problems[:20]) + '</ul>')
        else:
            rows.append('<p class="good">Walk test and structure checks pass.</p>')
    return '\n'.join(rows)


def render(root, *, report=None, title=None):
    """Return one self-contained HTML page for this workspace."""
    root = Path(root)
    if not root.is_dir():
        raise ValueError('Workspace does not exist.')
    notes = _notes(root)
    edges = _edges(notes, root)
    shown = notes[:MAX_NODES]
    kept = {note['path'] for note in shown}
    edges = [(source, target) for source, target in edges if source in kept and target in kept]
    name = html.escape(title or root.name)
    head = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<title>Map: {name}</title><style>'
            'body{font:14px/1.5 system-ui,sans-serif;margin:24px;color:#0f172a;background:#f8fafc}'
            'h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:22px 0 6px}'
            'svg{width:100%;height:auto;background:#fff;border:1px solid #e2e8f0;border-radius:10px}'
            'table{border-collapse:collapse}td,th{border:1px solid #e2e8f0;padding:4px 10px;text-align:left}'
            '.chip{display:inline-flex;align-items:center;gap:6px;margin-right:12px}'
            '.chip i{width:10px;height:10px;border-radius:50%;display:inline-block}'
            '.bad{color:#b91c1c}.good{color:#15803d}.empty{color:#64748b}'
            'code{background:#eef2ff;padding:1px 5px;border-radius:4px}'
            '</style></head><body>')
    body = [f'<h1>Map: {name}</h1>',
            f'<p>{len(notes)} notes, {len(edges)} links. Generated offline by Grove; '
            'nothing here loads from the network.</p>',
            _graph(shown, edges),
            _summary(root, report)]
    return head + '\n'.join(body) + '</body></html>\n'


def write(root, *, report=None, filename='_map.html'):
    """Write the map beside the workspace notes and return what was written."""
    root = Path(root)
    page = render(root, report=report)
    workspace = icm_core.Workspace(root)
    result = workspace.write_file(filename, page)
    if result.startswith('Error:'):
        raise ValueError(result[7:])
    return {'path': filename, 'chars': len(page), 'bytes': len(page.encode('utf-8')),
            'files': len([rel for rel, _ in icm_core._iter_files(root)])}
