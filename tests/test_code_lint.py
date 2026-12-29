"""Tranche 3: AST lint rules, delta semantics, and the safety() gate (#45)."""
import unittest

import autonomy_policy
import code_lint


def rules(source):
    return [(f['rule'], f['detail'], f['severity']) for f in code_lint.lint_source(source, 't.py')]


class LintSourceTests(unittest.TestCase):
    def test_detects_undefined_name_bare_except_and_syntax(self):
        self.assertIn(('undefined-name', 'missing_fn', 'error'),
                      rules("x = missing_fn(1)\n"))
        self.assertIn(('bare-except', 'except:', 'warning'),
                      rules("try:\n    pass\nexcept:\n    pass\n"))
        self.assertEqual(rules("def broken(:\n")[0][0], 'syntax-error')

    def test_no_false_positives_on_ordinary_patterns(self):
        clean = [
            "import os\nx = os.getcwd()\n",
            "from pathlib import Path\np = Path('.')\n",
            "def f(a, b=2, *args, **kw):\n    return a + b + len(args) + len(kw)\n",
            "xs = [i * i for i in range(10) if i > 1]\n",
            "def outer():\n    y = 1\n    def inner():\n        return y + 1\n    return inner\n",
            "if (n := 5) > 3:\n    print(n)\n",
            "class C:\n    val = 1\n    other = val + 1\n",
            "def f(items):\n    total = 0\n    for it in items:\n        total += it\n    return total\n",
            "try:\n    int('x')\nexcept ValueError as err:\n    print(err)\n",
            "with open('x') as fh:\n    data = fh.read()\n",
            "counter = 0\ndef bump():\n    global counter\n    counter += 1\n",
            "from somewhere import *\nthing = anything_at_all\n",
            "data = []\nresult = sorted(data, key=lambda item: item.name)\n",
            "def f():\n    return later_defined\n\nlater_defined = 3\n",
            "vals = [x for row in [[1]] for x in row]\n",
            "def decorator(fn):\n    return fn\n\n@decorator\ndef f():\n    pass\n",
        ]
        for source in clean:
            self.assertEqual(rules(source), [], source)

    def test_class_namespace_invisible_inside_methods(self):
        got = rules("class C:\n    val = 1\n    def m(self):\n        return val\n")
        self.assertIn(('undefined-name', 'val', 'error'), got)

    def test_undefined_name_reported_once_per_name(self):
        got = rules("def f():\n    return ghost + ghost\n")
        self.assertEqual([d for r, d, s in got if r == 'undefined-name'], ['ghost'])

    def test_oversized_source_skipped(self):
        self.assertEqual(code_lint.lint_source('x = 1\n' * (code_lint.MAX_SOURCE_BYTES // 2)), [])


class IntroducedTests(unittest.TestCase):
    def test_preexisting_findings_are_not_introduced(self):
        before = "try:\n    pass\nexcept:\n    pass\n"
        self.assertEqual(code_lint.introduced(before, before, 't.py'), [])
        fresh = code_lint.introduced(before, before + "z = nope\n", 't.py')
        self.assertEqual([(f['rule'], f['detail']) for f in fresh],
                         [('undefined-name', 'nope')])

    def test_fixing_syntax_introduces_nothing_breaking_does(self):
        self.assertEqual(code_lint.introduced("def broken(:\n", "x = 1\n", 't.py'), [])
        fresh = code_lint.introduced("x = 1\n", "def broken(:\n", 't.py')
        self.assertEqual([f['rule'] for f in fresh], ['syntax-error'])


class SafetyGateTests(unittest.TestCase):
    def test_lint_errors_gate_autonomous_apply(self):
        report = autonomy_policy.safety({'a.py': "x = 1\n"}, {'a.py': "x = missing_fn(1)\n"})
        self.assertTrue(report['requires_owner_permission'])
        self.assertTrue(any(f['rule'] == 'undefined-name' for f in report['lint_findings']))

    def test_lint_warnings_do_not_gate(self):
        report = autonomy_policy.safety(
            {'a.py': "x = 1\n"},
            {'a.py': "x = 1\ntry:\n    pass\nexcept:\n    pass\n"})
        self.assertFalse(report['requires_owner_permission'])
        self.assertTrue(any(f['rule'] == 'bare-except' for f in report['lint_findings']))

    def test_preexisting_lint_issues_do_not_gate(self):
        source = "try:\n    pass\nexcept:\n    pass\n"
        report = autonomy_policy.safety({'a.py': source}, {'a.py': source})
        self.assertFalse(report['requires_owner_permission'])
        self.assertEqual(report['lint_findings'], [])

    def test_risky_symbol_gate_unchanged(self):
        report = autonomy_policy.safety({'a.py': 'x=1'}, {'a.py': 'import os\nos.system("x")'})
        self.assertEqual(report['findings'][0]['symbol'], 'os.system')
        self.assertTrue(report['requires_owner_permission'])


if __name__ == '__main__':
    unittest.main()
