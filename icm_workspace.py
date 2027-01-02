"""Build and inspect ICM stage workspaces inside Grove.

Adopts the Build/Restructure modes of RinDig/icm-architect and the small
specialist/team shapes of RinDig/agentless, with two Grove-specific rules:

- A workspace is scaffolded by copying templates into a fresh folder, then
  validated with a cold walk test. Nothing moves to the next stage until its
  check passes, and the check stage runs on a fresh read of the output.
- Restructure mode is read-only: it inventories, classifies and finds referrers,
  then proposes a migration map. It never moves Grove's own files.
"""
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import icm_core
from icm_core import Workspace, safe_relative, status, walk_test

MAX_STAGES = 8
STAGE_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+){0,3}$')

CHECK_TOOL = '''#!/usr/bin/env python3
"""Standalone link and status check for an ICM workspace (stdlib only).

    python -I _tools/check.py
"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\\[[^\\]]*\\]\\((<[^>]+>|[^)\\s]+)\\)")
TICK = re.compile(r"`([^`\\s]+)`")
HEADING = re.compile(r"^(#{1,6})\\s+(.*?)\\s*#*\\s*$")

def check():
    problems = []
    for md in sorted(ROOT.rglob("*.md")):
        if any(p.startswith(".") or p in ("_archive", "_templates") for p in md.relative_to(ROOT).parts):
            continue
        text = md.read_text(encoding="utf-8", errors="replace")
        if text.startswith("<!-- generated"):
            continue
        in_inputs, fenced = False, False
        for line in text.splitlines():
            if line.strip().startswith(("```", "~~~")):
                fenced = not fenced
                continue
            if fenced:
                continue
            head = HEADING.match(line)
            if head:
                in_inputs = head.group(2).strip().lower() == "inputs"
                continue
            targets = [m.group(1).strip("<>") for m in LINK.finditer(line)]
            if in_inputs and line.lstrip().startswith(("-", "*", "|")):
                targets += TICK.findall(line)
            for target in targets:
                target = target.split("#", 1)[0].split("?", 1)[0]
                if not target or "{" in target or target.startswith(("http", "#")):
                    continue
                base = md.parent if (target.startswith(".") or "/" not in target) else ROOT
                if not (base / target).exists() and not (ROOT / target).exists():
                    if not (in_inputs and (base / target).parent.is_dir()):
                        problems.append(f"{md.relative_to(ROOT)}: {target}")
    return problems

if __name__ == "__main__":
    bad = check()
    print("OK: all paths resolve" if not bad else "Broken paths:\\n" + "\\n".join(bad))
    sys.exit(1 if bad else 0)
'''


def _slug(name):
    clean = re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')[:48]
    return clean or 'workspace'


def _entry(name, stages, description):
    first = f'stages/01_{stages[0]}/CONTEXT.md'
    check = f'stages/{len(stages) + 1:02d}_check/CONTEXT.md'
    return f"""# {name}

{description}

This folder is the workspace. Open the stage you are on and nothing else.

## Where things live

| Path | Holds |
|---|---|
| `CONTEXT.md` | the stages on one screen |
| `input/` | this run's material |
| `stages/` | the work in order; each stage writes to its own `output/` |
| `_shared/rules.md` | rules the work follows and the check tests |
| `_shared/done.md` | what the finished result holds |
| `_tools/check.py` | checks that links and Inputs paths resolve |
| `_archive/` | closed runs (created when the first run closes) |

## Route by what happened

| If | Go to |
|---|---|
| starting a new run | `{first}` |
| a stage's output was approved | the next numbered stage |
| the last work stage is done | `{check}` (fresh context, no edits) |
| the check says FIX | the stage the check names |
| asked for status | list `stages/*/output/` and `check.md` |
| the run is done | move `input/` and outputs to `_archive/` |

## Rule

Nothing moves on until the previous stage's check passes.
"""


def _root_context(name, stages):
    rows = []
    for index, stage in enumerate(stages, 1):
        reads = '`input/`, `_shared/`' if index == 1 else f'`../{index - 1:02d}_{stages[index - 2]}/output/`, `_shared/`'
        rows.append(f'| `{index:02d}_{stage}` | {stage.replace("-", " ")} | {reads} | `output/` |')
    rows.append(f'| `{len(stages) + 1:02d}_check` | test against done.md and rules.md | last `output/`, `_shared/` | `output/check.md` |')
    return f"""# {name}: the stages

One job per numbered folder. Each stage's output is the next stage's input.

| Stage | Job | Reads | Writes |
|---|---|---|---|
{chr(10).join(rows)}

## Inputs
- Every run: `_shared/rules.md`, `_shared/done.md`
- This run: `input/`

## Process
1. Start at `stages/01_{stages[0]}/CONTEXT.md`.
2. Do one stage, then stop for a person to read its output.
3. After the last work stage, run the check in a fresh context.

## Outputs
- The finished artifact in the last work stage's `output/`.

## Check
`python -I _tools/check.py` confirms links and Inputs paths resolve; a person
or the `{len(stages) + 1:02d}_check` contract decides SHIP or FIX.
"""


def _stage_context(index, stage, stages, assumed):
    prev = f'../{index - 1:02d}_{stages[index - 2]}/output/' if index > 1 else '../../input/'
    return f"""# {index:02d}_{stage}: {stage.replace('-', ' ')}

One job: {stage.replace('-', ' ')}.

## Inputs
- This run: `{prev}`
- Every run: `../../_shared/rules.md`, `../../_shared/done.md`

Do NOT load: other stages' references, `_archive/`.

## Process
1. If an input is missing or empty, stop and say which.
2. {assumed} Do the {stage.replace('-', ' ')} work following `_shared/rules.md`.
3. Produce the result in the shape `_shared/done.md` defines.

## Outputs
- `output/{stage}.md`

## Check
A person reads the output against `_shared/done.md` and approves it before
the next stage runs.
"""


def _check_context(index, stages, assumed):
    last = f'{len(stages):02d}_{stages[-1]}'
    return f"""# {index:02d}_check: test the result before it leaves

One job: say whether `{last}`'s result meets `_shared/done.md` and
`_shared/rules.md`. You did not write it. Do not fix it.

## Inputs
- This run: `../{last}/output/{stages[-1]}.md`
- This run: `../../input/`
- Every run: `../../_shared/done.md`, `../../_shared/rules.md`

Do not load: the work stages' contracts, `_archive/`.

## Steps
1. {assumed} Treat each line of `done.md` and each rule in `rules.md` as a test.
2. Write each FAIL with its item and a quote of the failing part, then the
   pass/fail counts.
3. End with SHIP if nothing failed, or FIX and the stage to run again.

## Output
- `output/check.md` (first line `pass` or `fail: <why>`)

## Check
A person reads the result and the FAILs together, then ships or sends it back.
"""


def build(base, name, *, stages=None, description='', rules=None, done=None):
    """Scaffold a small ICM workspace in a fresh folder and walk-test it."""
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError('Give the workspace a name of 1-80 characters.')
    name = name.strip()
    stages = ['draft'] if stages is None else list(stages)
    if not 1 <= len(stages) <= MAX_STAGES or not all(isinstance(s, str) and STAGE_RE.fullmatch(s) for s in stages):
        raise ValueError('Use 1 to 8 stage names in kebab-case (letters, digits, hyphens).')
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    target = base / _slug(name)
    if target.exists() and any(target.iterdir()):
        raise ValueError('That workspace folder already holds files; choose another name.')
    ws = Workspace(target)
    ws.mkdir('.')
    for folder in ('input', '_shared', '_tools', 'stages'):
        ws.mkdir(folder)
    assumed = '(assumed) ' if (rules is None or done is None) else ''
    ws.write_file('AGENTS.md', _entry(name, stages, description or f'{name}: a folder-workspace with one checked stage per stop.'))
    ws.write_file('CONTEXT.md', _root_context(name, stages))
    ws.write_file('_shared/rules.md', rules or """# Rules

The work follows these, and the check tests them.

## Rules
- (assumed) Every item in `input/` has a result.
- (assumed) Plain markdown, short sections, no placeholders left unfilled.

## Kept lessons

Lessons a person moved up from Proposed.

## Proposed

Lines waiting for a person to keep or cut.
""")
    ws.write_file('_shared/done.md', done or """# Done means

The check tests the finished result against each line.

- [ ] (assumed) Every item in `input/` has a result.
- [ ] (assumed) The result is plain markdown with a clear heading and no unfilled `{...}` placeholders.
- [ ] (assumed) Every factual claim is grounded in the inputs.
""")
    ws.write_file('_tools/check.py', CHECK_TOOL)
    for index, stage in enumerate(stages, 1):
        folder = f'stages/{index:02d}_{stage}'
        ws.mkdir(folder)
        ws.mkdir(f'{folder}/output')
        ws.write_file(f'{folder}/output/.gitkeep', '')
        ws.write_file(f'{folder}/CONTEXT.md', _stage_context(index, stage, stages, assumed))
    check_folder = f'stages/{len(stages) + 1:02d}_check'
    ws.mkdir(check_folder)
    ws.mkdir(f'{check_folder}/output')
    ws.write_file(f'{check_folder}/output/.gitkeep', '')
    ws.write_file(f'{check_folder}/CONTEXT.md', _check_context(len(stages) + 1, stages, assumed))
    result = walk_test(target)
    if not result['ok']:
        raise ValueError('Walk test failed: ' + '; '.join(result['problems'][:5]))
    return {'name': name, 'path': str(target), 'shape': 'specialist' if len(stages) == 1 else 'team',
            'stages': [f'{i:02d}_{s}' for i, s in enumerate(stages, 1)] + [f'{len(stages) + 1:02d}_check'],
            'files': sorted(rel for rel, _ in icm_core._iter_files(target)), 'walk': result}


def check(path, verdict, *, stage=None, detail=''):
    """Record a fresh-context check verdict in the named stage's output/check.md."""
    root = Path(path)
    if not root.is_dir():
        raise ValueError('Workspace does not exist.')
    stages = {p.name: p for p in (root / 'stages').iterdir() if p.is_dir()} if (root / 'stages').is_dir() else {}
    if not stages:
        raise ValueError('No stages in this workspace.')
    if stage is None:
        stage = next((name for name in sorted(stages, reverse=True) if name.endswith('_check')),
                     sorted(stages)[-1])
    if stage not in stages:
        raise ValueError('Unknown stage.')
    text = str(verdict or '').strip()
    lowered = text.casefold()
    if lowered in ('ship', 'pass', 'ok'):
        line = 'pass'
    elif lowered.startswith('fail:'):
        line = 'fail: ' + text[5:].strip()[:200]
    elif lowered.startswith(('fix', 'fail')):
        line = 'fail: ' + (text[:200] or 'check did not pass')
    else:
        raise ValueError('Verdict must be pass/SHIP or fail:/FIX with a reason.')
    content = line + '\n'
    if detail:
        content += '\n' + str(detail)[:4000].strip() + '\n'
    ws = Workspace(root)
    ws.write_file(f'stages/{stage}/output/check.md', content)
    return {'stage': stage, 'verdict': line, 'status': status(root)}


def archive(path, *, when=None):
    """Close a run by moving input files and stage outputs into _archive/<date>/."""
    import shutil
    root = Path(path)
    if not root.is_dir():
        raise ValueError('Workspace does not exist.')
    date = datetime.fromtimestamp(when, timezone.utc).strftime('%Y-%m-%d') if isinstance(when, (int, float)) else (
        when if isinstance(when, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', when)
        else datetime.now(timezone.utc).strftime('%Y-%m-%d'))
    folder = root / '_archive' / date
    suffix = 2
    while folder.exists():
        folder = root / '_archive' / f'{date}-{suffix}'
        suffix += 1
    folder.mkdir(parents=True)
    moved = []
    sources = [root / 'input'] + [p / 'output' for p in sorted((root / 'stages').iterdir()) if p.is_dir()]
    for source in sources:
        if not source.is_dir():
            continue
        for item in sorted(source.iterdir()):
            if item.name.startswith('.') or not item.is_file():
                continue
            dest = folder / f'{source.parent.name}-{item.name}' if source.name == 'output' else folder / item.name
            shutil.move(str(item), str(dest))
            moved.append(str(dest.relative_to(root)))
            ws = Workspace(root)
            ws.write_file(str(item.relative_to(root)) + '.gitkeep', '')
    return {'archive': str(folder.relative_to(root)), 'moved': moved}


def _classify(rel):
    low = rel.casefold()
    name = Path(rel).name.casefold()
    if name in ('agents.md', 'claude.md', 'gemini.md', 'context.md', '_index.md', 'index.md') and '/' not in rel:
        return 'catalog'
    if name.endswith('context.md') or name in ('skill.md', 'rules.md', 'done.md', 'questionnaire.md'):
        return 'contract'
    if rel.startswith(('_shared/', 'references/', '_config/', 'shared/', 'skills/', 'setup/')):
        return 'factory'
    if '/output/' in '/' + rel or rel.startswith(('input/', '_archive/')) or name.endswith(('.bak', '.old')):
        return 'product'
    return 'review'


def plan_restructure(root, *, limit=300):
    """Read-only ICM restructure inventory, referrer map and migration proposal."""
    root = Path(root)
    if not root.is_dir():
        raise ValueError('Folder does not exist.')
    files = [(rel, full) for rel, full in icm_core._iter_files(root)][:limit]
    contents = {}
    for rel, full in files:
        try:
            if os.path.getsize(full) <= icm_core.MAX_FILE_BYTES:
                contents[rel] = Path(full).read_text(encoding='utf-8', errors='replace')
        except OSError:
            pass
    rows = []
    for rel, full in files:
        rows.append({'path': rel, 'role': _classify(rel), 'bytes': os.path.getsize(full)})
    # Find what points at each file before proposing any move.
    referrers = {rel: [] for rel, _ in files}
    for src, text in contents.items():
        if src.endswith('_index.md'):
            continue
        for target in list(icm_core._LINK.finditer(text)) + list(icm_core._TICK.finditer(text)):
            value = (target.group(1) if hasattr(target, 'group') and target.lastindex else target.group(0)).strip('`<>')
            if not value or '{' in value or value.startswith(('http', '#')):
                continue
            value = value.split('#', 1)[0].split('?', 1)[0].rsplit('/', 1)[-1]
            for rel in referrers:
                if len(referrers[rel]) >= 10:
                    continue
                if Path(rel).name == value and rel != src and src not in referrers[rel]:
                    referrers[rel].append(src)
    # Case-folded destination collisions: copy/rename can overwrite on Windows/macOS.
    seen, collisions = {}, []
    for row in rows:
        key = row['path'].casefold()
        if key in seen and seen[key] != row['path']:
            collisions.append([seen[key], row['path']])
        seen[key] = row['path']
    proposal = []
    for row in rows:
        dest = {
            'catalog': 'AGENTS.md (or a one-line pointer to it)',
            'contract': 'stages/<NN>/CONTEXT.md or _shared/',
            'factory': '_shared/ or references/',
            'product': 'stages/<NN>/output/ or _archive/',
            'review': 'inspect before classifying',
        }[row['role']]
        proposal.append({'from': row['path'], 'role': row['role'], 'proposed': dest,
                         'referrers': referrers[row['path']]})
    return {'root': str(root), 'files': len(rows), 'roles': {
        role: sum(1 for r in rows if r['role'] == role)
        for role in ('catalog', 'contract', 'factory', 'product', 'review')},
        'proposal': proposal, 'collisions': collisions, 'moved': False,
        'note': 'Proposal only. icm_workspace.plan_restructure never moves or deletes files.'}
