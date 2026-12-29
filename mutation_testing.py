"""Bounded mutation testing for Grove's own modules (foundation audit #44).

``generate_mutants`` derives single-change variants of a source text via
the stdlib AST (arithmetic/boolean/comparison operator swaps, ``not``
negation, integer increments, boolean flips). ``assess`` runs a test
suite against the unmutated source first — a failing baseline raises
instead of producing a meaningless score — then against each mutant in a
throwaway directory with a per-mutant timeout. A mutant is *killed* when
the suite fails or times out. This is developer tooling for trusted code
(our own modules and their tests), run on the host or in CI; it never
executes workspace/driver code paths in the dashboard.
"""
import argparse
import ast
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MAX_MUTANTS = 200

_BINOP_SWAPS = {
    ast.Add: ast.Sub, ast.Sub: ast.Add,
    ast.Mult: ast.Div, ast.Div: ast.Mult,
    ast.FloorDiv: ast.Div, ast.Mod: ast.Mult,
}
_CMP_SWAPS = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE, ast.LtE: ast.Lt,
    ast.Gt: ast.GtE, ast.GtE: ast.Gt,
    ast.In: ast.NotIn, ast.NotIn: ast.In,
    ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}


def _mutations_for(node):
    """Yield (rule, apply) pairs for one AST node."""
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOP_SWAPS:
        replacement = _BINOP_SWAPS[type(node.op)]
        yield ('binop-%s' % replacement.__name__, lambda n=node, r=replacement: setattr(n, 'op', r()))
    elif isinstance(node, ast.AugAssign) and type(node.op) in _BINOP_SWAPS:
        replacement = _BINOP_SWAPS[type(node.op)]
        yield ('augop-%s' % replacement.__name__, lambda n=node, r=replacement: setattr(n, 'op', r()))
    elif isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP_SWAPS:
        replacement = _CMP_SWAPS[type(node.ops[0])]
        def apply_compare(n=node, r=replacement):
            n.ops[0] = r()
        yield ('compare-%s' % replacement.__name__, apply_compare)
    elif isinstance(node, ast.BoolOp):
        replacement = ast.Or if isinstance(node.op, ast.And) else ast.And
        yield ('boolop-%s' % replacement.__name__, lambda n=node, r=replacement: setattr(n, 'op', r()))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield ('not-to-neg', lambda n=node: setattr(n, 'op', ast.USub()))
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            yield ('bool-flip', lambda n=node: setattr(n, 'value', not n.value))
        elif isinstance(node.value, int):
            yield ('int-increment', lambda n=node: setattr(n, 'value', n.value + 1))


def generate_mutants(source, max_mutants=MAX_MUTANTS):
    """Derive up to ``max_mutants`` single-change variants of ``source``."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        raise ValueError('Cannot mutate unparseable source: %s' % exc) from exc
    nodes = list(ast.walk(tree))
    mutants = []
    for index, node in enumerate(nodes):
        for rule, _apply in _mutations_for(node):
            if len(mutants) >= max_mutants:
                return mutants
            cloned = copy.deepcopy(tree)
            cloned_node = list(ast.walk(cloned))[index]
            _apply_by_rule(cloned_node, rule)
            ast.fix_missing_locations(cloned)
            try:
                mutated = ast.unparse(cloned)
            except (ValueError, RecursionError):
                continue
            mutants.append(dict(id=len(mutants), line=getattr(node, 'lineno', 0) or 0,
                                rule=rule, source=mutated))
    return mutants



def _apply_by_rule(node, rule):
    for clone_rule, clone_apply in _mutations_for(node):
        if clone_rule == rule:
            clone_apply()
            return
    raise AssertionError('mutation rule vanished on clone: %s' % rule)


def _run_suite(folder, timeout):
    command = [sys.executable, '-I', '-B', '-m', 'unittest', 'discover', '-p', 'test_*.py']
    try:
        proc = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=timeout)
        return proc.returncode == 0, False
    except subprocess.TimeoutExpired:
        return False, True


def assess(source, tests, *, timeout=10, max_mutants=100):
    """Mutation score of ``source`` against ``tests`` ({filename: source}).

    The unmutated baseline must pass first. Returns totals plus per-mutant
    outcomes; a mutant is killed when the suite fails or times out.
    """
    if not isinstance(tests, dict) or not tests:
        raise ValueError('Mutation testing needs at least one test module.')
    mutants = generate_mutants(source, max_mutants=max_mutants)

    def run_once(candidate_source):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'target.py').write_text(candidate_source, encoding='utf-8')
            for name, content in tests.items():
                (root / Path(name).name).write_text(content, encoding='utf-8')
            return _run_suite(folder, timeout)

    passed, _timed_out = run_once(source)
    if not passed:
        raise ValueError('Tests do not pass on the unmutated source; mutation score would be meaningless.')
    results = []
    killed = 0
    for mutant in mutants:
        passed, timed_out = run_once(mutant['source'])
        mutant_killed = not passed
        killed += 1 if mutant_killed else 0
        results.append(dict(id=mutant['id'], line=mutant['line'], rule=mutant['rule'],
                            killed=mutant_killed, timeout=timed_out))
    total = len(mutants)
    return dict(total=total, killed=killed, survived=total - killed,
                score=round(killed / total, 4) if total else None, results=results)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--target', required=True, help='Python module under test (imported as target)')
    parser.add_argument('--tests', required=True, help='Directory containing test_*.py modules')
    parser.add_argument('--max-mutants', type=int, default=100)
    parser.add_argument('--timeout', type=float, default=10)
    args = parser.parse_args(argv)
    source = Path(args.target).read_text(encoding='utf-8')
    tests = {path.name: path.read_text(encoding='utf-8')
             for path in sorted(Path(args.tests).glob('test_*.py'))}
    report = assess(source, tests, timeout=args.timeout, max_mutants=args.max_mutants)
    print(json.dumps(report, indent=2))
    return 0 if report['survived'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
