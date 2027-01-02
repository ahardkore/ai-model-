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
from icm_core import Workspace, context_bundle, safe_relative, status, walk_test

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
                targets += [t for t in TICK.findall(line) if "/" in t or "." in t]
            for target in targets:
                target = target.split("#", 1)[0].split("?", 1)[0]
                if not target or "{" in target or target.startswith(("http", "#")):
                    continue
                if "/" not in target and "." not in target:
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

STATUS_TOOL = '''#!/usr/bin/env python3
"""Print the pipeline picture for this workspace (stdlib only).

    python -I _tools/status.py

This is the `status` trigger from `_core/CONVENTIONS.md`: a stage with files
in `output/` (anything but `.gitkeep`) is COMPLETE, otherwise PENDING.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def stages():
    return sorted(p for p in (ROOT / "stages").glob("*") if p.is_dir())


def diagram():
    found = stages()
    if not found:
        return ROOT.name + ": no stages yet"
    names, cells = [], []
    for stage in found:
        output = stage / "output"
        files = [f.name for f in output.glob("*") if f.name != ".gitkeep"] if output.is_dir() else []
        names.append("[" + stage.name + "]")
        cells.append("COMPLETE" if files else "PENDING")
    width = [max(len(names[i]), len(cells[i]), 12) for i in range(len(names))]
    arrow = "  ------>  "
    return "\n".join([
        "Pipeline Status: " + ROOT.name,
        "",
        "  " + arrow.join(names[i].center(width[i]) for i in range(len(names))),
        "  " + arrow.join(cells[i].center(width[i]) for i in range(len(names))),
    ])


if __name__ == "__main__":
    print(diagram())
    sys.exit(0)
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
| `setup/` | the one-time questionnaire this workspace is configured with |
| `skills/` | optional bundled skills; a stage names the file it needs |
| `_archive/` | closed runs (created when the first run closes) |

## Route by what happened

| If | Go to |
|---|---|
| starting a new run | `{first}` |
| a stage's output was approved | the next numbered stage |
| the last work stage is done | `{check}` (fresh context, no edits) |
| the check says FIX | the stage the check names |
| asked for status | list `stages/*/output/` and `check.md` |
| asked for the pipeline picture | `python -I _tools/status.py` (or `/icm status <name>`) |
| setting the workspace up | `setup/questionnaire.md`: answer once, replace `{{PLACEHOLDERS}}` |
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


def diagram(root):
    """ASCII pipeline picture, the `status` trigger from _core/CONVENTIONS.md."""
    root = Path(root)
    found = _stage_dirs(root)
    if not found:
        return f'{root.name}: no stages yet'
    names, cells, notes = [], [], []
    for stage in found:
        output = stage / 'output'
        files = [p.name for p in output.glob('*') if p.name != '.gitkeep'] if output.is_dir() else []
        names.append(f'[{stage.name}]')
        cells.append('COMPLETE' if files else 'PENDING')
        notes.append('(' + (files[0] if len(files) == 1 else f'{len(files)} files') + ')' if files else '(empty)')
    width = [max(len(names[i]), len(cells[i]), len(notes[i]), 12) for i in range(len(names))]
    arrow = '  ------>  '
    lines = [f'Pipeline: {root.name}', '',
             '  ' + arrow.join(name.center(width[i]) for i, name in enumerate(names)),
             '  ' + arrow.join(cell.center(width[i]) for i, cell in enumerate(cells)),
             '  ' + arrow.join(note.center(width[i]) for i, note in enumerate(notes))]
    return '\n'.join(lines)


def _questionnaire(name, stages):
    """The one-time setup questionnaire, in the shape `_core/templates` defines."""
    rows = []
    for index, stage in enumerate(stages, 1):
        rows.append(f'{{{{STAGE_{index:02d}_READY}}}}')
    return f"""# Onboarding questionnaire: {name}

Read this when someone types `setup`. Ask every question in one pass, in one
message, then replace the placeholders and check none are left.

## Questions

1. What is this workspace for, in one sentence?
   - Placeholder: `{{{{WORKSPACE_PURPOSE}}}}`
   - Files: `AGENTS.md`, `CONTEXT.md`
   - Default: the description it was created with

2. Who reads the result, and what do they do with it?
   - Placeholder: `{{{{READER}}}}`
   - Files: `_shared/rules.md`
   - Default: the person who runs the stages

3. What does "done" mean for a run here? One line per test.
   - Placeholder: `{{{{DONE_LINES}}}}`
   - Files: `_shared/done.md`
   - Default: keep the lines already there

4. Which stages does a run actually need? (drop folders you will not use)
   - Type: selection, comma separated
   - Options: {', '.join(stages)}

5. Are there reference files or skills a stage should load every time?
   - Placeholder: `{{{{REFERENCE_LIST}}}}`
   - Files: `skills/README.md`
   - Default: none

## After onboarding

Replace every placeholder above, then scan the workspace for `{{{{` and ask for
whatever is still missing. Nothing else in the workspace is a placeholder.
"""


def _skills_readme():
    return """# Skills

A skill is a folder with a `SKILL.md`: domain knowledge a stage loads on
demand, not something the workspace copies into its own rules.

```
skills/<name>/SKILL.md        what the skill is for, and when to load it
skills/<name>/rules/          longer rule files, loaded by the skill
skills/<name>/scripts/        helpers the skill runs
```

A stage names the skill file it needs in its `Inputs` section, exactly like
any other reference. Leave this folder empty when no skill applies: an empty
shelf is honest, a made-up one is not.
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

## Checkpoints
| After step | Show | Decide |
|---|---|---|
| 2 | the draft plus what you are unsure about | keep going, or change the angle |

## Audit
| Check | Pass condition |
|---|---|
| Done lines | Every line of `_shared/done.md` is answered in the output |
| Rules | No rule in `_shared/rules.md` is broken |
| Grounding | Every claim traces to `input/` or `_shared/` |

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


def workspace_path(base, name):
    """Folder for a named stage workspace (same slug rule as build)."""
    return Path(base) / _slug(name)


def _stage_dirs(root):
    folder = Path(root) / 'stages'
    return sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith('.')) if folder.is_dir() else []


def active_stage(root, stages=None):
    """First stage with no result yet, else the last stage (usually the check)."""
    dirs = _stage_dirs(root) if stages is None else list(stages)
    for stage in dirs:
        output = stage / 'output'
        done = any(p.is_file() and not p.name.startswith('.') and p.name != 'check.md'
                   for p in output.iterdir()) if output.is_dir() else False
        if not done:
            return stage
    return dirs[-1] if dirs else None


def brief(root, *, budget_chars=6000, stage=None):
    """Fresh-context brief for one stage: the method's cold start, rendered.

    Reads only the entry catalog, the stage contract, the shared rules, the
    done definition and this run's material list, inside a character budget.
    That is exactly what a person (or a small model) needs to do one stage
    without the rest of the workspace in context.
    """
    root = Path(root)
    if not root.is_dir():
        raise ValueError('Workspace does not exist.')
    stages = _stage_dirs(root)
    if not stages:
        raise ValueError('No stages in this workspace.')
    if stage:
        matches = [s for s in stages if s.name == stage or s.name.endswith('_' + str(stage))]
        if not matches:
            raise ValueError('Unknown stage.')
        chosen = matches[0]
    else:
        chosen = active_stage(root, stages)
    budget_chars = max(600, min(int(budget_chars), 16000))
    ws = Workspace(root)
    bundle = context_bundle(ws, ['AGENTS.md', f'stages/{chosen.name}/CONTEXT.md',
                                 '_shared/rules.md', '_shared/done.md'], budget_chars,
                            label=f'ICM stage brief: {root.name} / {chosen.name}')
    listing = _run_material(root, stages, chosen)
    text = (bundle['text'] + '\n\n' + listing).strip()
    return {'workspace': root.name, 'stage': chosen.name, 'text': text,
            'chars': len(text), 'est_tokens': icm_core._estimate_tokens(text),
            'files_read': bundle['files_read'], 'budget_chars': budget_chars,
            'status': status(root)}


def _run_material(root, stages, current):
    input_dir = root / 'input'
    inputs = sorted(p.name for p in input_dir.iterdir()
                    if p.is_file() and not p.name.startswith('.')) if input_dir.is_dir() else []
    lines = ['## This run\'s material', '',
             '- `input/`: ' + (', '.join(inputs[:20]) if inputs else
                               'empty - add files, or paste the material into your message')]
    approved = []
    for stage in stages:
        if stage.name >= current.name:
            continue
        output = stage / 'output'
        files = sorted(p.name for p in output.iterdir()
                       if p.is_file() and not p.name.startswith('.')) if output.is_dir() else []
        if files:
            approved.append(f'`stages/{stage.name}/output/{files[-1]}`')
    if approved:
        lines.append('- earlier output: ' + ', '.join(approved[-3:]))
    lines.append(f'- write the result to `stages/{current.name}/output/`'
                 f' (dashboard **Record pass**, or `/icm save {root.name}`)')
    return '\n'.join(lines)


def save_output(path, text, *, stage=None, filename='output.md'):
    """Write one stage result into that stage's `output/` folder."""
    root = Path(path)
    if not root.is_dir():
        raise ValueError('Workspace does not exist.')
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Nothing to save.')
    if len(text.encode('utf-8')) > icm_core.MAX_FILE_BYTES:
        raise ValueError('That result is larger than the 64 KiB stage limit; split it.')
    stages = _stage_dirs(root)
    if not stages:
        raise ValueError('No stages in this workspace.')
    if stage:
        matches = [s for s in stages if s.name == stage or s.name.endswith('_' + str(stage))]
        if not matches:
            raise ValueError('Unknown stage.')
        chosen = matches[0]
    else:
        chosen = active_stage(root, stages)
    if chosen.name.endswith('_check'):
        raise ValueError('The check stage records a verdict, not a result; use check().')
    name = re.sub(r'[^a-z0-9._-]+', '-', str(filename).casefold()).strip('-.')[:60]
    if not name.endswith('.md'):
        name += '.md'
    if name in ('.md', 'check.md'):
        name = 'output.md'
    rel = f'stages/{chosen.name}/output/{name}'
    ws = Workspace(root)
    result = ws.write_file(rel, text if text.endswith('\n') else text + '\n')
    if result.startswith('Error:'):
        raise ValueError(result[7:])
    return {'stage': chosen.name, 'path': rel, 'chars': len(text), 'status': status(root)}


def system_map(root, *, limit=300, generated=None, budget_chars=6000):
    """Readable, read-only system map of a folder: icm-architect's fifth form.

    Composes the restructure inventory into something a person can read: entry
    points, stage order, role counts, files nothing points at, the largest
    files and the checks that fail. It moves nothing.
    """
    root = Path(root)
    if not root.is_dir():
        raise ValueError('Folder does not exist.')
    plan = plan_restructure(root, limit=limit)
    rows = plan['proposal']
    date = generated or datetime.now(timezone.utc).strftime('%Y-%m-%d')
    entries = [row for row in rows if row['role'] == 'catalog']
    orphans = [row for row in rows if not row['referrers'] and row['role'] in ('factory', 'contract', 'review')]
    largest = sorted(rows, key=lambda row: -row['bytes'])[:8]
    lines = [f'# System map: {root.name or "."}', '',
             f'Read-only inventory generated {date}. Nothing was moved or renamed.', '',
             '## Entry points', '']
    if entries:
        for row in entries[:8]:
            lines.append(f'- `{row["from"]}` ({row["bytes"]} bytes, {len(row["referrers"])} referrer(s))')
    else:
        lines.append('- none: add a root `AGENTS.md` that routes to the shelves')
    state = status(root)
    if state['stages']:
        lines += ['', '## Stages', '', '| Stage | Outputs | Verdict |', '|---|---|---|']
        for row in state['stages']:
            lines.append(f'| `{row["stage"]}` | {len(row["outputs"])} | {row["verdict"] or "-"} |')
        lines.append('')
        lines.append(f'Current stage: `{state["current"] or "not started"}`; '
                     f'last verdict: {state["verdict"] or "none"}.')
    lines += ['', '## Roles', '', '| Role | Files | Meaning |', '|---|---|---|']
    meaning = {'catalog': 'routing only, no facts', 'contract': 'one stage, Inputs/Process/Outputs/Check',
               'factory': 'stable rules and references', 'product': "this run's artifacts",
               'review': 'not classified yet'}
    for role in ('catalog', 'contract', 'factory', 'product', 'review'):
        lines.append(f'| {role} | {plan["roles"][role]} | {meaning[role]} |')
    if orphans:
        lines += ['', '## Nothing points at these', '']
        for row in orphans[:10]:
            lines.append(f'- `{row["from"]}` ({row["role"]})')
        if len(orphans) > 10:
            lines.append(f'- ... and {len(orphans) - 10} more')
    if largest:
        lines += ['', '## Largest files', '']
        for row in largest:
            lines.append(f'- `{row["from"]}` - {row["bytes"]} bytes ({row["role"]})')
    problems = []
    if plan['collisions']:
        problems.append('case-folded name collisions: ' + '; '.join(' / '.join(pair) for pair in plan['collisions'][:5]))
    broken = icm_core.links(root)
    if broken:
        problems.append(f'{len(broken)} broken path(s); first: {broken[0]["from"]} -> {broken[0]["target"]}')
    lines += ['', '## Checks', '']
    lines += [f'- {item}' for item in problems] if problems else ['- links resolve and no name collisions']
    text = '\n'.join(lines)
    if len(text) > budget_chars:
        text = text[:budget_chars] + '\n[system map truncated]'
    return {'root': str(root), 'text': text, 'files': plan['files'], 'roles': plan['roles'],
            'entry_points': [row['from'] for row in entries], 'orphans': [row['from'] for row in orphans],
            'problems': problems, 'moved': False}


def build(base, name, *, stages=None, description='', rules=None, done=None, form='pipeline'):
    """Scaffold a small ICM workspace in a fresh folder and walk-test it."""
    if form != 'pipeline':
        import icm_forms
        return icm_forms.build_form(base, name, form, stages=stages, description=description)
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
    ws.write_file('_tools/status.py', STATUS_TOOL)
    ws.mkdir('setup')
    ws.write_file('setup/questionnaire.md', _questionnaire(name, stages))
    ws.mkdir('skills')
    ws.write_file('skills/README.md', _skills_readme())
    import icm_forms
    ws.write_file('_tools/index.py', icm_forms.INDEX_TOOL)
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
    return {'name': name, 'path': str(target), 'form': 'pipeline',
            'shape': 'specialist' if len(stages) == 1 else 'team',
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
    stage_dirs = sorted(p for p in (root / 'stages').iterdir() if p.is_dir()) if (root / 'stages').is_dir() else []
    sources = [root / 'input'] + [p / 'output' for p in stage_dirs]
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
        proposal.append({'from': row['path'], 'role': row['role'], 'bytes': row['bytes'],
                         'proposed': dest, 'referrers': referrers[row['path']]})
    return {'root': str(root), 'files': len(rows), 'roles': {
        role: sum(1 for r in rows if r['role'] == role)
        for role in ('catalog', 'contract', 'factory', 'product', 'review')},
        'proposal': proposal, 'collisions': collisions, 'moved': False,
        'note': 'Proposal only. icm_workspace.plan_restructure never moves or deletes files.'}
