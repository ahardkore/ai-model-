"""Dependency audit: dated exceptions, runtime files, and the Pillow floor (stdlib only, no network)."""
from contextlib import redirect_stdout
import datetime
import io
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import dependency_audit as audit

ROOT = Path(__file__).resolve().parent.parent


class DatedExceptions(unittest.TestCase):
    def test_an_exception_expires_after_its_date_not_on_it(self):
        item = {'id': 'CVE-0000-0000', 'package': 'x', 'expires': '2027-06-30', 'reason': 'test'}
        self.assertEqual(audit.expired(datetime.date(2027, 6, 30), [item]), [])
        self.assertEqual([i['id'] for i in audit.expired(datetime.date(2027, 7, 1), [item])], ['CVE-0000-0000'])

    def test_the_script_refuses_to_run_after_an_exception_expires(self):
        with patch.object(audit.subprocess, 'run') as run, redirect_stdout(io.StringIO()):
            self.assertEqual(audit.main(today=datetime.date(2027, 7, 1)), 1)
            run.assert_not_called()

    def test_every_exception_has_a_reason_and_a_valid_expiry(self):
        for item in audit.EXCEPTIONS:
            with self.subTest(item=item['id']):
                self.assertRegex(item['id'], r'^(CVE|GHSA)-')
                self.assertTrue(item['reason'])
                datetime.date.fromisoformat(item['expires'])

    def test_the_command_ignores_only_the_listed_advisories(self):
        command = audit.audit_command(ROOT / 'requirements.txt', audit.EXCEPTIONS)
        self.assertEqual(command[:3], ['pip-audit', '-r', str(ROOT / 'requirements.txt')])
        self.assertEqual(command.count('--ignore-vuln'), len(audit.EXCEPTIONS))
        self.assertIn('CVE-2026-137940', command)
        self.assertEqual(audit.audit_command(ROOT / 'requirements.txt', ())[-1:], ['off'])


class RuntimeFiles(unittest.TestCase):
    def test_every_audited_requirements_file_exists(self):
        for name in audit.REQUIREMENT_FILES:
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file())

    def test_pillow_is_floored_to_the_release_that_fixes_the_known_cves(self):
        text = (ROOT / 'requirements.txt').read_text(encoding='utf-8')
        self.assertRegex(text, r'(?m)^pillow>=13\.0\.0$')

    def test_the_ci_job_runs_the_audit_with_a_pinned_pip_audit(self):
        text = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')
        self.assertIn('dependency-audit:', text)
        self.assertIn('python -m pip install pip-audit==2.10.1', text)
        self.assertIn('run: python dependency_audit.py', text)
        self.assertTrue(re.search(r'dependency-audit:\n(?:    .*\n|\n)*?    timeout-minutes: \d+', text))


if __name__ == '__main__':
    unittest.main()
