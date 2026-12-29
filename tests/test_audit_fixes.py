"""Regression tests for the full-repository audit fixes.

Each test pins one bug found during the audit sweep: synthetic inputs
only, no network (DNS/transport are patched where needed).
"""
import ast
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class ChartsFixesTests(unittest.TestCase):
    def test_pie_short_labels_rejected_instead_of_index_error(self):
        import charts
        # Fuzz seeds 42/999/31337 crashed with IndexError here.
        with self.assertRaises(ValueError):
            charts.build_svg({'type': 'pie', 'labels': ['A'], 'values': [1, 2, 3]})
        with self.assertRaises(ValueError):
            charts.build_svg({'type': 'donut', 'labels': ['A', 'B'], 'values': [1]})

    def test_huge_single_value_does_not_divide_by_zero(self):
        import charts
        # Fuzz seed 1234: range expansion of +/-1.0 is a no-op at 1e30 and
        # used to end in ZeroDivisionError while plotting.
        for spec in ({'type': 'pie', 'values': [10 ** 30]},
                     {'type': 'line', 'values': [10 ** 30]},
                     {'type': 'scatter', 'points': [[10 ** 30, 10 ** 30]]},
                     {'type': 'bar', 'values': [10 ** 30]}):
            svg = charts.build_svg(spec)
            self.assertTrue(svg.startswith('<svg'), spec)

    def test_huge_int_overflow_is_value_error(self):
        import charts
        with self.assertRaises(ValueError):
            charts.build_svg({'type': 'bar', 'values': [10 ** 400]})


class RefactorFixesTests(unittest.TestCase):
    def _refused(self, source, old='f', new='g'):
        import refactor
        with self.assertRaises(ValueError):
            refactor.rename_top_level(source, old, new)

    def test_except_as_binding_refused(self):
        self._refused("def f():\n    try:\n        pass\n    except Exception as f:\n        return f\n")

    def test_walrus_binding_refused(self):
        self._refused("def f():\n    if (f := 3):\n        return f\n")

    def test_lambda_parameter_binding_refused(self):
        self._refused("def f():\n    return (lambda f: f)(1)\n")

    def test_match_captures_refused(self):
        self._refused("def f(x):\n    match x:\n        case f:\n            return f\n")
        self._refused("def f(x):\n    match x:\n        case [f, *rest]:\n            return f\n")
        self._refused("def f(x):\n    match x:\n        case {'k': 1, **f}:\n            return f\n")

    def test_del_binding_refused(self):
        self._refused("def f():\n    del f\n")

    def test_all_entries_follow_rename(self):
        import refactor
        source = '__all__ = ["helper", "other"]\n\ndef helper():\n    return 1\n'
        renamed = refactor.rename_top_level(source, 'helper', 'assist')
        self.assertIn('assist', renamed.splitlines()[0])
        self.assertNotIn('helper', renamed.splitlines()[0])

    def test_string_annotations_follow_rename(self):
        import refactor
        source = "def helper(items: 'list[helper]') -> 'helper':\n    return items\n"
        renamed = refactor.rename_top_level(source, 'helper', 'assist')
        self.assertIn('list[assist]', renamed)
        self.assertIn("'assist'", renamed)


class CodeLintFixesTests(unittest.TestCase):
    def test_match_captures_are_bound(self):
        import code_lint
        source = ("def f(cmd):\n    match cmd:\n        case [first, *rest]:\n"
                  "            return first, rest\n"
                  "        case {'key': value, **others}:\n"
                  "            return value, others\n")
        undefined = [f for f in code_lint.lint_source(source) if f['rule'] == 'undefined-name']
        self.assertEqual(undefined, [])

    def test_string_annotation_import_is_a_use(self):
        import code_lint
        source = "from typing import Optional\n\ndef f(x: 'Optional[int]') -> int:\n    return 0\n"
        self.assertEqual([f for f in code_lint.lint_source(source)
                          if f['rule'] == 'unused-import'], [])
        fixed, applied = code_lint.suggest_fixes(source)
        self.assertIn('Optional', fixed)
        self.assertEqual([a for a in applied if a['rule'] == 'unused-import'], [])

    def test_suggest_fixes_never_deletes_shared_line(self):
        import code_lint
        source = "import os; x = 1\n"
        fixed, applied = code_lint.suggest_fixes(source)
        self.assertEqual(fixed, source)
        self.assertEqual(applied, [])

    def test_genuine_undefined_still_flagged(self):
        import code_lint
        undefined = [f['detail'] for f in code_lint.lint_source("def f():\n    return nosuch()\n")
                     if f['rule'] == 'undefined-name']
        self.assertEqual(undefined, ['nosuch'])


class QuarantineQueryTests(unittest.TestCase):
    class _Response:
        def __init__(self, status, body=b'', headers=None):
            self.status = status
            self._body = body
            self._headers = headers or {}

        def getheader(self, name, default=None):
            return self._headers.get(name, default)

        def read(self, _n=-1):
            body, self._body = self._body, b''
            return body

    def _fetch(self, responses):
        import quarantine_download
        requests = []

        class FakeConnection:
            def __init__(self, host, timeout=None):
                self.host = host

            def request(self, method, target, headers=None):
                requests.append(target)
                self._response = responses.pop(0)

            def getresponse(self):
                return self._response

            def close(self):
                pass

        sink = io.BytesIO()
        with patch.object(quarantine_download.web_access, 'resolve_public',
                          return_value=['93.184.216.34']), \
             patch.object(quarantine_download, 'HTTPSConnection', FakeConnection), \
             patch.object(quarantine_download.politeness.PACER, 'wait', lambda host: None):
            result = quarantine_download._fetch_to_file(
                'https://example.com/dl/file.bin?token=abc&sig=xyz', sink, 1024 * 1024, 60)
        return requests, result

    def test_query_string_is_sent(self):
        requests, (size, _sha, _ct, final_url) = self._fetch(
            [self._Response(200, b'payload', {'Content-Type': 'application/octet-stream'})])
        self.assertEqual(requests, ['/dl/file.bin?token=abc&sig=xyz'])
        self.assertEqual(size, 7)

    def test_redirect_query_string_is_preserved(self):
        requests, _result = self._fetch([
            self._Response(302, b'', {'Location': 'https://cdn.example.com/final?sig=xyz'}),
            self._Response(200, b'ok', {'Content-Type': 'application/octet-stream'}),
        ])
        self.assertEqual(requests, ['/dl/file.bin?token=abc&sig=xyz', '/final?sig=xyz'])


class HostmodsFixesTests(unittest.TestCase):
    def test_vm_disk_size_reaches_artifact(self):
        import hostmods
        xml = hostmods.generate('vm', {'name': 'build-1', 'vcpus': 2,
                                       'memory_mb': 4096, 'disk_gb': 40})['build-1.xml']
        self.assertIn('qemu-img create -f qcow2 <path> 40G', xml)

    def test_vm_disk_size_with_image_path(self):
        import hostmods
        xml = hostmods.generate('vm', {'name': 'b2', 'vcpus': 1, 'memory_mb': 512,
                                       'disk_gb': 8,
                                       'image_path': '/var/lib/vm/b2.qcow2'})['b2.xml']
        self.assertIn('qemu-img create -f qcow2 /var/lib/vm/b2.qcow2 8G', xml)

    def test_newline_in_sysctl_filename_rejected(self):
        import hostmods
        with self.assertRaises(ValueError):
            hostmods.generate('sysctl', {'settings': {'a.b': 1},
                                         'file_name': 'evil\n.conf'})

    def test_mixed_type_sysctl_keys_rejected(self):
        import hostmods
        with self.assertRaises(ValueError):
            hostmods.generate('sysctl', {'settings': {1: 'x', 'a.b': 2}})

    def test_kernel_module_c_strings_escaped(self):
        import hostmods
        source = hostmods.generate('kernel_module', {
            'name': 'm1', 'license': 'GPL\\',
            'description': 'a"b\\c'})['m1.c']
        self.assertIn('MODULE_LICENSE("GPL\\\\");', source)
        self.assertIn('MODULE_DESCRIPTION("a\\"b\\\\c");', source)


class PersistenceFixesTests(unittest.TestCase):
    def _cron(self, schedule):
        import persistence
        return persistence.generate('cron', {'name': 'job', 'schedule': schedule,
                                             'user': 'root', 'command': '/bin/true'})

    def test_out_of_range_cron_fields_rejected(self):
        for schedule in ('99 * * * *', '* 24 * * *', '*/0 * * * *', '0 0 32 * *',
                         '0 0 * 13 *', '0 0 * * 8', '5-2 * * * *'):
            with self.subTest(schedule=schedule), self.assertRaises(ValueError):
                self._cron(schedule)

    def test_valid_cron_ranges_and_steps_accepted(self):
        for schedule in ('*/15 0-23/2 1,15 * 1-5', '0 9-17 * * 1-5', '0 0 * * 7'):
            with self.subTest(schedule=schedule):
                self.assertIn('job.cron', self._cron(schedule))

    def test_newline_in_name_rejected(self):
        import persistence
        with self.assertRaises(ValueError):
            persistence.generate('cron', {'name': 'job\n', 'schedule': '* * * * *',
                                          'user': 'root', 'command': '/bin/true'})


class CredentialsFixesTests(unittest.TestCase):
    def test_roundtrip_and_private_mode(self):
        import credentials
        with TemporaryDirectory() as folder:
            vault = Path(folder) / 'v.enc'
            credentials.set_credential(vault, 'api.key', 's3cret', 'passphrase-1')
            self.assertEqual(credentials.get_credential(vault, 'api.key', 'passphrase-1'), 's3cret')
            self.assertEqual(stat.S_IMODE(vault.stat().st_mode), 0o600)

    def test_newline_name_rejected(self):
        import credentials
        with TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                credentials.set_credential(Path(folder) / 'v.enc', 'bad\nname', 'x',
                                           'passphrase-1')

    def test_malformed_entry_shape_is_value_error(self):
        import credentials
        with TemporaryDirectory() as folder:
            vault = Path(folder) / 'v.enc'
            credentials._save(vault, {'entries': {'k': {'value': 42}}}, 'passphrase-1')
            with self.assertRaises(ValueError):
                credentials.get_credential(vault, 'k', 'passphrase-1')
            credentials._save(vault, {'entries': {'k': 'not-a-dict'}}, 'passphrase-1')
            with self.assertRaises(ValueError):
                credentials.get_credential(vault, 'k', 'passphrase-1')
            self.assertEqual(credentials.list_credentials(vault, 'passphrase-1'),
                               [dict(name='k', created=None, expires=None, expired=True)])


class MailToolsFixesTests(unittest.TestCase):
    def _send(self, **overrides):
        import mail_tools
        args = dict(host='smtp.example.com', username='u', password='p',
                    sender='a@b.com', recipients=['c@d.com'], subject='s', body='b')
        args.update(overrides)
        with patch.object(mail_tools, 'resolve_public', return_value=['203.0.113.9']):
            return mail_tools.send_mail(**args)

    def test_newline_sender_rejected(self):
        with self.assertRaises(ValueError):
            self._send(sender='a@b.com\n')

    def test_newline_recipient_rejected(self):
        with self.assertRaises(ValueError):
            self._send(recipients=['c@d.com\n'])

    def test_unbounded_timeouts_rejected(self):
        for timeout in (0, -3, 9999, '10', True):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                self._send(timeout=timeout)


class BuildgenDepcheckTemplatesFixesTests(unittest.TestCase):
    def test_buildgen_backslash_rejected(self):
        import buildgen
        with self.assertRaises(ValueError):
            buildgen.pyproject({'name': 'x', 'version': '1\\', 'dependencies': []})

    def test_buildgen_duplicate_target_rejected(self):
        import buildgen
        with self.assertRaises(ValueError):
            buildgen.makefile({'targets': [{'name': 'a', 'recipe': ['true']},
                                           {'name': 'a', 'recipe': ['true']}]})

    def test_depcheck_prefix_match_semantics(self):
        import depcheck
        result = depcheck.check_requirements(
            "pkg==1.2.*\nother!=1.2.*\nbad>=1.2.*\nplain==1.2.3\n",
            {'pkg': '1.2.9', 'other': '1.2.9', 'bad': '1.2.9', 'plain': '1.2.3'})
        status = {entry['name']: entry['status'] for entry in result['requirements']}
        self.assertEqual(status, {'pkg': 'satisfied', 'other': 'mismatch',
                                  'bad': 'invalid', 'plain': 'satisfied'})

    def test_templates_escape_single_quote(self):
        import templates
        out, _count = templates.render("{{x}}", {'x': "<a href='u'>"}, escape_html=True)
        self.assertIn('&#x27;', out)
        self.assertNotIn("href='u'", out)


class ReplicationFixesTests(unittest.TestCase):
    def _prepare(self, files):
        import replication
        with patch.object(replication, 'resolve_public', return_value=['203.0.113.10']):
            return replication.prepare_replica(
                ROOT, '203.0.113.10', acknowledged=True, installer_confirmed=True,
                allowed_hosts=['203.0.113.10'], files=files)

    def test_backslash_archive_name_rejected(self):
        import replication
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'a\\b.txt'
            path.write_bytes(b'x')
            with self.assertRaises(ValueError):
                self._prepare([(path, 'a\\b.txt')])

    def test_manifest_size_is_actual_content_size(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'ok.txt'
            path.write_bytes(b'abc')
            _bundle, manifest = self._prepare([(path, 'ok.txt')])
            self.assertEqual(manifest['files'][0]['size'], 3)


class PrivateWriterTests(unittest.TestCase):
    def test_symlink_target_refused_and_victim_untouched(self):
        import charts
        with TemporaryDirectory() as folder:
            victim = Path(folder) / 'victim.svg'
            victim.write_text('original')
            link = Path(folder) / 'chart.svg'
            link.symlink_to(victim)
            with self.assertRaises(OSError):
                charts.write_svg(link, {'type': 'bar', 'values': [1, 2]})
            self.assertEqual(victim.read_text(), 'original')

    def test_artifact_created_private(self):
        import charts
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'chart.svg'
            charts.write_svg(target, {'type': 'bar', 'values': [1, 2]})
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            # A pre-existing loose file is tightened to 0600 on rewrite.
            target.chmod(0o644)
            charts.write_svg(target, {'type': 'bar', 'values': [3]})
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class XmlGuardTests(unittest.TestCase):
    PAYLOAD = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lollollol">]> '
               b'<root xmlns:w="urn:x"><w:p><w:t>&lol;</w:t></w:p></root>')

    def test_docx_stream_rejects_doctype(self):
        import books
        with self.assertRaises(ValueError):
            list(books.docx_sections(io.BytesIO(self.PAYLOAD)))

    def test_docx_stream_rejects_padded_doctype(self):
        import books
        padded = (b'<?xml version="1.0"?><!-- ' + b'x' * 5000 +
                  b' --><!DOCTYPE d [<!ENTITY x "y">]><root><p><t>t</t></p></root>')
        with self.assertRaises(ValueError):
            list(books.docx_sections(io.BytesIO(padded)))

    def test_docx_stream_accepts_plain_markup(self):
        import books
        good = b'<root xmlns:w="urn:x"><w:p><w:t>one</w:t></w:p></root>'
        self.assertEqual(list(books.docx_sections(io.BytesIO(good))), [('body', 'one\n')])

    def test_pack_xml_rejects_doctype(self):
        import packs08
        from xml.etree import ElementTree
        hostile = ('<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x "y">]>'
                   '<facts><fact><name>&x;</name></fact></facts>')
        with self.assertRaises(ValueError):
            list(ElementTree.iterparse(packs08._PrologGuard(io.StringIO(hostile))))

    def test_worker_rejects_doctype_document(self):
        import zipfile
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'hostile.docx'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('word/document.xml', self.PAYLOAD)
            result = subprocess.run(
                [sys.executable, str(ROOT / 'web_document_worker.py'), str(path), 'docx'],
                capture_output=True, text=True, timeout=60, cwd=str(ROOT))
            self.assertNotEqual(result.returncode, 0)


class SubprocessTimeoutSourceTests(unittest.TestCase):
    """Guard: runtime systemctl/download calls must stay time-bounded."""

    def test_no_unbounded_subprocess_run_in_runtime(self):
        offenders = []
        for path in ROOT.glob('*.py'):
            if path.name in ('run_tests.py', 'test_hardening.py', 'test_runtime.py'):
                continue
            tree = ast.parse(path.read_text(encoding='utf-8', errors='replace'))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
                        and func.value.id == 'subprocess'
                        and func.attr in ('run', 'call', 'check_call', 'check_output')):
                    if not any(k.arg == 'timeout' for k in node.keywords):
                        offenders.append('%s:%d' % (path.name, node.lineno))
        self.assertEqual(offenders, [])


if __name__ == '__main__':
    unittest.main()
