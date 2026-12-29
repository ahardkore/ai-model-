"""Tranche 3: stdlib-trace coverage driver and runner wiring (#44)."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import code_runner
from code_runner import _parse_coverage, run_coverage

DRIVER = Path(__file__).resolve().parents[1] / 'coverage_driver.py'
MARKER = 'GROVE_COVERAGE_JSON '


def run_driver(temp):
    return subprocess.run([sys.executable, str(DRIVER)], cwd=temp,
                          capture_output=True, text=True, timeout=60)


class DriverEndToEndTests(unittest.TestCase):
    """The driver itself is trusted Grove code; run it on a benign sample."""

    def test_partial_coverage_and_exit_zero(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'samplemod.py').write_text(
                "def called():\n    return 1\n\n\ndef uncalled():\n    return 2\n")
            (root / 'test_sample.py').write_text(
                "import unittest\nfrom samplemod import called\n"
                "class T(unittest.TestCase):\n"
                "    def test_called(self):\n"
                "        self.assertEqual(called(), 1)\n")
            proc = run_driver(temp)
            self.assertEqual(proc.returncode, 0, proc.stderr[-500:])
            lines = [l for l in proc.stdout.splitlines() if l.startswith(MARKER)]
            self.assertEqual(len(lines), 1)
            payload = json.loads(lines[0][len(MARKER):])
            self.assertEqual(payload['tests'], 1)
            row = payload['files']['samplemod.py']
            self.assertGreaterEqual(row['covered'], 1)
            self.assertLess(row['covered'], row['executable'])  # uncalled() body missed

    def test_failing_tests_exit_one_but_still_report(self):
        with TemporaryDirectory() as temp:
            Path(temp, 'test_bad.py').write_text(
                "import unittest\nclass T(unittest.TestCase):\n"
                "    def test_bad(self):\n        self.assertEqual(1, 2)\n")
            proc = run_driver(temp)
            self.assertEqual(proc.returncode, 1)
            self.assertTrue(any(l.startswith(MARKER) for l in proc.stdout.splitlines()))


class ParseCoverageTests(unittest.TestCase):
    def test_valid_marker_line(self):
        output = 'noise\n' + MARKER + json.dumps(
            {'tests': 3, 'files': {'a.py': {'executable': 10, 'covered': 7}}}) + '\n'
        self.assertEqual(_parse_coverage(output),
                         {'tests': 3, 'files': {'a.py': {'executable': 10, 'covered': 7,
                                                          'percent': 70.0}}})

    def test_missing_or_malformed_marker_is_none(self):
        self.assertIsNone(_parse_coverage('nothing'))
        self.assertIsNone(_parse_coverage(MARKER + '{bad json'))
        self.assertIsNone(_parse_coverage(MARKER + json.dumps({'files': 'nope'})))

    def test_implausible_counts_are_dropped(self):
        output = MARKER + json.dumps({'tests': 'many', 'files': {
            'ok.py': {'executable': 4, 'covered': 4},
            'bad.py': {'executable': 4, 'covered': 9},
            'bad2.py': {'executable': 'x', 'covered': 1}}})
        parsed = _parse_coverage(output)
        self.assertEqual(parsed['tests'], 0)
        self.assertEqual(list(parsed['files']), ['ok.py'])
        self.assertEqual(parsed['files']['ok.py']['percent'], 100.0)


class RunCoverageWiringTests(unittest.TestCase):
    def test_driver_draft_injected_and_output_parsed(self):
        workspace = Mock()
        workspace.read = Mock(return_value=None)
        marker_line = MARKER + json.dumps(
            {'tests': 1, 'files': {'mod.py': {'executable': 4, 'covered': 1}}})
        captured = {}

        def fake_prepare(folder, ws, drafts):
            captured['drafts'] = drafts
            return sorted(drafts)

        def fake_execute(invocation, name):
            captured['invocation'] = invocation
            return 0, 'test output\n' + marker_line + '\n', None

        with patch('code_runner._resolve_image', return_value='local/image:1'), \
                patch('code_runner._prepare', side_effect=fake_prepare), \
                patch('code_runner._execute', side_effect=fake_execute), \
                patch('code_runner._result', return_value={}):
            result = run_coverage(workspace)
        drafts = captured['drafts']
        self.assertIn('grove_coverage_driver.py', drafts)
        before, after = drafts['grove_coverage_driver.py']
        self.assertIsNone(before)
        self.assertIn('GROVE_COVERAGE_JSON', after)  # trusted driver source injected
        self.assertIn('grove_coverage_driver.py', captured['invocation'])
        self.assertEqual(result['coverage']['files']['mod.py'],
                         {'executable': 4, 'covered': 1, 'percent': 25.0})

    def test_existing_workspace_driver_file_is_the_base(self):
        workspace = Mock()
        workspace.read = Mock(return_value='# workspace copy\n')
        captured = {}

        def fake_prepare(folder, ws, drafts):
            captured['drafts'] = drafts
            return sorted(drafts)

        with patch('code_runner._resolve_image', return_value='local/image:1'), \
                patch('code_runner._prepare', side_effect=fake_prepare), \
                patch('code_runner._execute', return_value=(1, 'boom', 'failed')), \
                patch('code_runner._result', return_value={}):
            result = run_coverage(workspace)
        before, after = captured['drafts']['grove_coverage_driver.py']
        self.assertEqual(before, '# workspace copy\n')  # snapshot consistency base
        self.assertIsNone(result['coverage'])           # no marker -> None, not a crash


if __name__ == '__main__':
    unittest.main()
