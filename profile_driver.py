"""In-container stdlib-profile driver (foundation audit #24).

Injected into the isolated snapshot by ``code_runner.run_profile`` as the
draft ``grove_profile_driver.py`` (the runner's draft always wins over a
workspace file of the same name). Mirrors the runner's unittest harness
(discover ``test*.py`` in the project root, exit 2 when none, 0/1 by
result) but runs the suite under ``cProfile`` and prints one
``GROVE_PROFILE_JSON`` line with the top project functions by cumulative
time. Standard library only; the profiled code runs inside the same
network-none, read-only container as normal test runs.
"""
import cProfile
import io
import json
from pathlib import Path
import pstats
import sys
import unittest

MARKER = 'GROVE_PROFILE_JSON '
_MAX_FUNCTIONS = 25


def main():
    root = Path.cwd().resolve()
    try:
        suite = unittest.defaultTestLoader.discover('.', pattern='test*.py')
    except Exception as exc:  # discovery itself can fail on broken imports
        print('Profile discovery failed: %s' % exc, flush=True)
        print(MARKER + json.dumps({'tests': 0, 'functions': []}), flush=True)
        return 1
    total = suite.countTestCases()
    profiler = cProfile.Profile()
    profiler.enable()
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    profiler.disable()
    rows = []
    try:
        stats = pstats.Stats(profiler, stream=io.StringIO())
        # pstats tuples are (cc, nc, tt, ct, callers).
        for (filename, line, name), (_cc, calls, tottime, cumtime, _callers) in stats.stats.items():
            try:
                resolved = Path(filename).resolve()
                if not resolved.is_file():
                    continue
                relative = resolved.relative_to(root)
            except (OSError, RuntimeError, ValueError):
                continue
            rows.append(dict(func='%s:%d(%s)' % (relative.as_posix(), line, name),
                             calls=int(calls), tottime=round(float(tottime), 4),
                             cumtime=round(float(cumtime), 4)))
    except Exception:  # profiling is advisory; never fail a decided test run
        rows = []
    rows.sort(key=lambda row: (-row['cumtime'], row['func']))
    print(MARKER + json.dumps({'tests': total, 'functions': rows[:_MAX_FUNCTIONS]},
                              sort_keys=True), flush=True)
    if total == 0:
        return 2
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
