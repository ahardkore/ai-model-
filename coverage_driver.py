"""In-container stdlib-trace coverage driver (foundation audit #44).

Injected into the isolated snapshot by ``code_runner.run_coverage`` as the
draft ``grove_coverage_driver.py`` (the runner's draft always wins over a
workspace file of the same name). Mirrors the runner's unittest harness
(discover ``test*.py`` in the project root, exit 2 when none, 0/1 by
result) but runs the suite under ``trace.Trace`` and prints one
``GROVE_COVERAGE_JSON`` line with per-file executable/covered line counts
for project Python files. Standard library only; the traced code runs
inside the same network-none, read-only container as normal test runs.
"""
import json
from pathlib import Path
import sys
import trace
import unittest

MARKER = 'GROVE_COVERAGE_JSON '
# trace.find_executable_linenos is public in newer Pythons, private in 3.11.
_find_executable = getattr(trace, 'find_executable_linenos', None) or trace._find_executable_linenos
_EXCLUDED = frozenset(('__pycache__', 'node_modules', 'venv', 'build', 'dist'))
_MAX_FILES = 512


def _project_files(root):
    found = []
    try:
        candidates = sorted(root.rglob('*.py'))
    except OSError:
        return found
    for path in candidates:
        try:
            relative = path.relative_to(root)
        except ValueError:
            continue
        if any(part in _EXCLUDED for part in relative.parts):
            continue
        found.append(path)
        if len(found) >= _MAX_FILES:
            break
    return found


def coverage_report(counts, root):
    """Combine executed-line counts with executable lines per project file."""
    executed_by_path = {}
    for filename, lineno in counts:
        try:
            key = str(Path(filename).resolve())
        except (OSError, RuntimeError):
            continue
        executed_by_path.setdefault(key, set()).add(lineno)
    files = {}
    for path in _project_files(root):
        try:
            executable = {line for line in _find_executable(str(path)) if line > 0}
        except (OSError, SyntaxError, ValueError):
            continue
        if not executable:
            continue
        executed = executed_by_path.get(str(path.resolve()), set())
        covered = len(executable & executed)
        relative = path.relative_to(root).as_posix()
        files[relative] = dict(executable=len(executable), covered=covered)
    return files


def main():
    root = Path.cwd().resolve()
    try:
        suite = unittest.defaultTestLoader.discover('.', pattern='test*.py')
    except Exception as exc:  # discovery itself can fail on broken imports
        print('Coverage discovery failed: %s' % exc, flush=True)
        print(MARKER + json.dumps({'tests': 0, 'files': {}}), flush=True)
        return 1
    total = suite.countTestCases()
    tracer = trace.Trace(count=1, trace=0, ignoredirs=[sys.prefix, sys.exec_prefix])
    result = tracer.runfunc(unittest.TextTestRunner(verbosity=1).run, suite)
    counts = tracer.results().counts
    try:
        files = coverage_report(counts, root)
    except Exception:  # coverage is advisory; never fail a decided test run
        files = {}
    print(MARKER + json.dumps({'tests': total, 'files': files}, sort_keys=True), flush=True)
    if total == 0:
        return 2
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
