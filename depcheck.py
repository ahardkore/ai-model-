"""Dependency pin checker for requirements text (foundation audit #30).

``check_requirements`` parses requirement lines (``name[extras]`` with
``==``, ``>=``, ``<=``, ``~=``, ``>``, ``<``, ``!=`` clauses) and compares
them against a supplied ``{distribution: version}`` mapping — the CLI
builds that mapping from ``importlib.metadata``. Version comparison is a
documented simplification of PEP 440 (dotted numeric components compared
with zero padding; pre/post/dev suffixes are not interpreted), which is
enough to catch missing, unpinned, and mismatched pins for Grove's own
requirements files without vendoring ``packaging``. Environment markers
(after ``;``) are recorded but not evaluated. This checks pins; it does
not resolve/download/install anything (no resolver engine, by design).
"""
import argparse
import json
from pathlib import Path
import re

MAX_LINES = 1000
MAX_LINE_CHARS = 500
_NAME = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?\s*(.*)$')
_CLAUSE = re.compile(r'^(===|==|>=|<=|~=|!=|>|<)\s*([A-Za-z0-9][A-Za-z0-9.!+_-]*(?:\.\*)?)$')


def normalize(name):
    return re.sub(r'[-_.]+', '-', str(name)).lower()


def _version_tuple(version):
    parts = []
    for piece in re.split(r'[.]', str(version)):
        match = re.match(r'(\d+)', piece)
        parts.append(int(match.group(1)) if match else 0)
    return tuple(parts) if parts else (0,)


def _compare(left, right):
    size = max(len(left), len(right))
    left = left + (0,) * (size - len(left))
    right = right + (0,) * (size - len(right))
    return (left > right) - (left < right)


def _satisfies(installed, op, wanted):
    have = _version_tuple(installed)
    if wanted.endswith('.*') and op in ('==', '!='):
        prefix = _version_tuple(wanted[:-2])
        padded = have + (0,) * max(0, len(prefix) - len(have))
        matched = padded[:len(prefix)] == prefix
        return matched if op == '==' else not matched
    want = _version_tuple(wanted)
    if op in ('==', '==='):
        return _compare(have, want) == 0
    if op == '!=':
        return _compare(have, want) != 0
    if op == '>=':
        return _compare(have, want) >= 0
    if op == '<=':
        return _compare(have, want) <= 0
    if op == '>':
        return _compare(have, want) > 0
    if op == '<':
        return _compare(have, want) < 0
    if op == '~=':
        if _compare(have, want) < 0:
            return False
        if len(want) < 2:
            return _compare(have, want) == 0
        upper = want[:-2] + (want[-2] + 1,)
        return _compare(have, upper) < 0
    return False


def check_requirements(text, installed):
    """Check requirement lines against an installed {name: version} mapping."""
    if not isinstance(text, str):
        raise ValueError('Requirements must be text.')
    if not isinstance(installed, dict):
        raise ValueError('Installed mapping must be a dict.')
    installed_map = {normalize(name): str(version) for name, version in installed.items()}
    lines = text.splitlines()
    if len(lines) > MAX_LINES:
        raise ValueError('Requirements file exceeds the line limit.')
    entries = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if len(line) > MAX_LINE_CHARS or line.startswith('-'):
            entries.append(dict(requirement=line[:MAX_LINE_CHARS], name=None,
                                extras=[], specifiers=[], marker=None,
                                installed=None, status='invalid'))
            continue
        body, marker = (line.split(';', 1) + [None])[:2] if ';' in line else (line, None)
        match = _NAME.fullmatch(body.strip())
        if not match:
            entries.append(dict(requirement=line, name=None, extras=[], specifiers=[],
                                marker=marker.strip() if marker else None,
                                installed=None, status='invalid'))
            continue
        name, extras_raw, spec_raw = match.group(1), match.group(2), match.group(3).strip()
        extras = sorted(part.strip() for part in (extras_raw or '').split(',') if part.strip())
        specifiers = []
        valid = True
        if spec_raw:
            for clause in spec_raw.split(','):
                clause_match = _CLAUSE.fullmatch(clause.strip())
                if not clause_match:
                    valid = False
                    break
                if clause_match.group(2).endswith('.*') and clause_match.group(1) not in ('==', '!='):
                    valid = False
                    break
                specifiers.append(dict(op=clause_match.group(1),
                                       version=clause_match.group(2)))
        version = installed_map.get(normalize(name))
        if not valid:
            status = 'invalid'
        elif version is None:
            status = 'missing'
        elif not specifiers:
            status = 'unpinned'
        elif all(_satisfies(version, spec['op'], spec['version']) for spec in specifiers):
            status = 'satisfied'
        else:
            status = 'mismatch'
        entries.append(dict(requirement=line, name=name, extras=extras,
                            specifiers=specifiers,
                            marker=marker.strip() if marker else None,
                            installed=version, status=status))
    summary = dict(total=len(entries), satisfied=0, missing=0, mismatch=0,
                   unpinned=0, invalid=0)
    for entry in entries:
        summary[entry['status']] += 1
    return dict(requirements=entries, summary=summary)


def _installed_from_metadata():
    try:
        from importlib import metadata
    except ImportError:  # pragma: no cover - very old interpreters
        return {}
    installed = {}
    for dist in metadata.distributions():
        try:
            installed[dist.metadata['Name']] = dist.version
        except Exception:
            continue
    return installed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('requirements', help='Path to a requirements text file')
    args = parser.parse_args(argv)
    text = Path(args.requirements).read_text(encoding='utf-8')
    report = check_requirements(text, _installed_from_metadata())
    print(json.dumps(report, indent=2))
    summary = report['summary']
    return 0 if summary['missing'] == summary['mismatch'] == summary['invalid'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
