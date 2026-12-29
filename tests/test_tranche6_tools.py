"""Foundation tranche 6: XLSX (#102), EPUB (#114), MessagePack (#7),
mutation testing (#44), runner profiling (#24), lint warnings (#45/#183)."""
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET
import zipfile

import code_lint
import epubgen
import msgpack_codec
import mutation_testing
import xlsxgen
from code_runner import _parse_profile, run_profile

PROFILE_DRIVER = Path(__file__).resolve().parents[1] / 'profile_driver.py'
PROFILE_MARKER = 'GROVE_PROFILE_JSON '


class XlsxGenTests(unittest.TestCase):
    ROWS = [['Name', 'Score', 'Passed'], ['Ada & Co', 9.5, True], ['Bob', 4, False]]

    def test_minimal_archive_and_sheet(self):
        data = xlsxgen.build_xlsx(self.ROWS)
        archive = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(archive.namelist(),
                         ['[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml',
                          'xl/_rels/workbook.xml.rels', 'xl/worksheets/sheet1.xml'])
        for name in archive.namelist():
            ET.fromstring(archive.read(name))
        sheet = archive.read('xl/worksheets/sheet1.xml').decode('utf-8')
        self.assertIn('Ada &amp; Co', sheet)
        self.assertIn('<v>9.5</v>', sheet)
        self.assertIn('r="C2" t="b"', sheet)
        self.assertIn('r="A2" t="inlineStr"', sheet)

    def test_output_is_deterministic(self):
        self.assertEqual(xlsxgen.build_xlsx(self.ROWS), xlsxgen.build_xlsx(self.ROWS))

    def test_bad_rows_rejected(self):
        for bad in ([], 'x', [[float('nan')]], [[float('inf')]], [[object()]],
                    [[1] * (xlsxgen.MAX_COLS + 1)],
                    [['x']] * (xlsxgen.MAX_ROWS + 1)):
            with self.subTest(bad=type(bad)), self.assertRaises(ValueError):
                xlsxgen.build_xlsx(bad)

    def test_none_cells_omitted(self):
        sheet = zipfile.ZipFile(io.BytesIO(xlsxgen.build_xlsx([[None, 'x']]))).read(
            'xl/worksheets/sheet1.xml').decode('utf-8')
        self.assertNotIn('r="A1"', sheet)
        self.assertIn('r="B1"', sheet)

    def test_write_xlsx_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'sheet.xlsx'
            record = xlsxgen.write_xlsx(target, self.ROWS)
            self.assertEqual(record['name'], 'sheet.xlsx')
            self.assertEqual(record['rows'], 3)
            self.assertEqual(record['cells'], 9)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.assertEqual(record['size'], target.stat().st_size)


class EpubGenTests(unittest.TestCase):
    TEXT = "Front matter.\n\n# First Chapter\nHello & <world>.\n\n# Second\nEnd."

    def test_minimal_archive_and_chapters(self):
        data = epubgen.build_epub(self.TEXT, 'My Book', 'Ada')
        archive = zipfile.ZipFile(io.BytesIO(data))
        names = archive.namelist()
        self.assertEqual(names[0], 'mimetype')
        self.assertEqual(archive.getinfo('mimetype').compress_type, zipfile.ZIP_STORED)
        self.assertEqual(archive.read('mimetype'), b'application/epub+zip')
        self.assertIn('OEBPS/content.opf', names)
        self.assertIn('OEBPS/nav.xhtml', names)
        self.assertEqual(len([n for n in names if n.startswith('OEBPS/ch')]), 3)
        for name in names[1:]:
            ET.fromstring(archive.read(name))
        opf = archive.read('OEBPS/content.opf').decode('utf-8')
        self.assertIn('<dc:title>My Book</dc:title>', opf)
        self.assertIn('<dc:creator>Ada</dc:creator>', opf)
        chapter = archive.read('OEBPS/ch2.xhtml').decode('utf-8')
        self.assertIn('<h1>First Chapter</h1>', chapter)
        self.assertIn('Hello &amp; &lt;world&gt;.', chapter)

    def test_output_is_deterministic(self):
        self.assertEqual(epubgen.build_epub(self.TEXT), epubgen.build_epub(self.TEXT))

    def test_oversized_rejected(self):
        with self.assertRaises(ValueError):
            epubgen.build_epub('x' * (epubgen.MAX_TEXT_CHARS + 1))

    def test_write_epub_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'book.epub'
            record = epubgen.write_epub(target, self.TEXT)
            self.assertEqual(record['name'], 'book.epub')
            self.assertEqual(record['chapters'], 3)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class ArtifactDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.workspace = SimpleNamespace(root=Path(self.temp.name))
        self.bot = Mock()

    def tearDown(self):
        self.temp.cleanup()

    def test_xlsx_and_epub_write_actions(self):
        from dashboard_coding import handle_coding
        record = handle_coding(
            {'session': 't6', 'action': 'xlsxWrite', 'name': 'data.xlsx',
             'text': json.dumps([['a', 1], ['b', 2]])},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        landed = Path(self.temp.name) / 'artifacts' / 'data.xlsx'
        self.assertTrue(landed.is_file())
        self.assertEqual(record['path'], 'artifacts/data.xlsx')
        record = handle_coding(
            {'session': 't6', 'action': 'epubWrite', 'name': 'book',
             'text': '# One\nText.', 'title': 'T'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/book.epub')
        self.assertEqual(record['chapters'], 1)  # no front-matter chapter

    def test_xlsx_write_rejects_bad_json(self):
        from dashboard_coding import handle_coding
        with self.assertRaises(ValueError):
            handle_coding({'session': 't6', 'action': 'xlsxWrite',
                           'name': 'd', 'text': 'not json'},
                          code_workspace=self.workspace, bot=self.bot, preview=False)


class MsgpackTests(unittest.TestCase):
    def test_known_encodings(self):
        self.assertEqual(msgpack_codec.dumps(None), b'\xc0')
        self.assertEqual(msgpack_codec.dumps(True), b'\xc3')
        self.assertEqual(msgpack_codec.dumps(1), b'\x01')
        self.assertEqual(msgpack_codec.dumps('a'), b'\xa1a')
        self.assertEqual(msgpack_codec.loads(b'\x92\x01\x02'), [1, 2])
        self.assertEqual(msgpack_codec.loads(b'\x81\xa1a\x01'), {'a': 1})

    def test_round_trip_values(self):
        values = [None, True, False, 0, 127, 128, 65536, 2 ** 64 - 1, -33, -(2 ** 63),
                  3.14, float('inf'), '', 'héllo', b'\x00\xff', [], [1, [2]],
                  {'a': 1, 7: 'intkey', None: True}, (1, 2)]
        for value in values:
            with self.subTest(value=repr(value)[:40]):
                encoded = msgpack_codec.dumps(value)
                decoded = msgpack_codec.loads(encoded)
                self.assertEqual(msgpack_codec.dumps(decoded), encoded)  # byte-stable

    def test_strict_decode(self):
        for bad in (b'', b'\xc1', b'\x92\x01', b'\x01\x02', b'\xa1\xff', b'\xd4\x00\x00'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                msgpack_codec.loads(bad)

    def test_out_of_range_and_unsupported_encode(self):
        for bad in (2 ** 64, -(2 ** 63) - 1, object(), {(): 1}):
            with self.subTest(bad=repr(bad)[:30]), self.assertRaises(ValueError):
                msgpack_codec.dumps(bad)

    def test_deep_nesting_rejected(self):
        deep = 1
        for _ in range(msgpack_codec.MAX_DEPTH + 5):
            deep = [deep]
        with self.assertRaises(ValueError):
            msgpack_codec.dumps(deep)
        with self.assertRaises(ValueError):
            msgpack_codec.loads(b'\x91' * (msgpack_codec.MAX_DEPTH + 5) + b'\x01')


class LintWarningTests(unittest.TestCase):
    def rules(self, source):
        return {(f['rule'], f['detail']) for f in code_lint.lint_source(source, 't.py')}

    def test_unused_imports(self):
        self.assertIn(('unused-import', 'os'), self.rules("import os\nx = 1\n"))
        self.assertNotIn(('unused-import', 'os'), self.rules("import os\nx = os.getcwd()\n"))
        self.assertIn(('unused-import', 'Path'),
                      self.rules("from pathlib import Path\nx = 1\n"))
        self.assertNotIn(('unused-import', 'y'),
                         self.rules("from x import y as y\n__all__ = ['y']\n"))
        self.assertNotIn(('unused-import', 'annotations'),
                         self.rules("from __future__ import annotations\nx = 1\n"))

    def test_insecure_patterns(self):
        self.assertIn(('shell-true', 'shell=True'),
                      self.rules("import subprocess\ncmd = 'x'\nsubprocess.run(cmd, shell=True)\n"))
        self.assertIn(('tls-verification-disabled', 'verify=False'),
                      self.rules("url = 'u'\nsession.get(url, verify=False)\n"))
        self.assertIn(('weak-hash', 'hashlib.md5'),
                      self.rules("import hashlib\ndata = b''\nhashlib.md5(data)\n"))
        self.assertIn(('weak-hash', 'hashlib.sha1'),
                      self.rules("from hashlib import sha1\ndata = b''\nsha1(data)\n"))
        self.assertIn(('pickle-deserialization', 'pickle.loads'),
                      self.rules("import pickle\nblob = b''\npickle.loads(blob)\n"))
        self.assertIn(('pickle-deserialization', 'pickle.load'),
                      self.rules("from pickle import load\nfh = None\nload(fh)\n"))

    def test_clean_patterns_do_not_warn(self):
        self.assertNotIn(('shell-true', 'shell=True'),
                         self.rules("import subprocess\ncmd = 'x'\nsubprocess.run(cmd, shell=False)\n"))
        self.assertNotIn(('pickle-deserialization', 'pickle.loads'),
                         self.rules("import json\ntext = '{}'\njson.loads(text)\n"))

    def test_warnings_are_warnings_not_errors(self):
        findings = code_lint.lint_source(
            "import os\nimport subprocess\ncmd = 'x'\nsubprocess.run(cmd, shell=True)\n", 't.py')
        self.assertTrue(findings)
        self.assertTrue(all(f['severity'] == 'warning' for f in findings))


class MutationTestingTests(unittest.TestCase):
    SOURCE = ("def add(a, b):\n    return a + b\n")
    TESTS = {'test_target.py': (
        "import unittest\nfrom target import add\n"
        "class T(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")}

    def test_mutants_generated_and_killed(self):
        mutants = mutation_testing.generate_mutants(self.SOURCE)
        self.assertTrue(mutants)
        self.assertTrue(all(m['source'] != self.SOURCE for m in mutants))
        report = mutation_testing.assess(self.SOURCE, self.TESTS, timeout=10)
        self.assertEqual(report['total'], len(mutants))
        self.assertEqual(report['killed'] + report['survived'], report['total'])
        self.assertGreaterEqual(report['killed'], 1)

    def test_failing_baseline_raises(self):
        bad = {'test_target.py': self.TESTS['test_target.py'].replace('5)', '3)')}
        with self.assertRaises(ValueError):
            mutation_testing.assess(self.SOURCE, bad, timeout=10)

    def test_unparseable_source_rejected(self):
        with self.assertRaises(ValueError):
            mutation_testing.generate_mutants('def broken(:\n')


class ProfileDriverTests(unittest.TestCase):
    def test_driver_reports_project_functions(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'slowmod.py').write_text(
                "def busy(n):\n    total = 0\n"
                "    for i in range(n):\n        total += i * i\n    return total\n")
            (root / 'test_slow.py').write_text(
                "import unittest\nfrom slowmod import busy\n"
                "class T(unittest.TestCase):\n"
                "    def test_busy(self):\n        self.assertGreater(busy(500), 0)\n")
            proc = subprocess.run([sys.executable, str(PROFILE_DRIVER)], cwd=temp,
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr[-500:])
            lines = [l for l in proc.stdout.splitlines() if l.startswith(PROFILE_MARKER)]
            self.assertEqual(len(lines), 1)
            payload = json.loads(lines[0][len(PROFILE_MARKER):])
            self.assertEqual(payload['tests'], 1)
            self.assertTrue(any('slowmod.py' in row['func'] for row in payload['functions']))


class ParseProfileTests(unittest.TestCase):
    def test_valid_marker_line(self):
        output = 'noise\n' + PROFILE_MARKER + json.dumps(
            {'tests': 2, 'functions': [
                {'func': 'mod.py:1(f)', 'calls': 3, 'tottime': 0.1, 'cumtime': 0.2}]}) + '\n'
        parsed = _parse_profile(output)
        self.assertEqual(parsed['tests'], 2)
        self.assertEqual(parsed['functions'][0]['func'], 'mod.py:1(f)')

    def test_malformed_marker_is_none(self):
        self.assertIsNone(_parse_profile('nothing'))
        self.assertIsNone(_parse_profile(PROFILE_MARKER + '{bad json'))
        self.assertIsNone(_parse_profile(PROFILE_MARKER + json.dumps({'functions': 'nope'})))

    def test_implausible_rows_dropped(self):
        output = PROFILE_MARKER + json.dumps({'tests': 'many', 'functions': [
            {'func': 'ok.py:1(f)', 'calls': 1, 'tottime': 0.0, 'cumtime': 0.0},
            {'func': 'bad.py:1(g)', 'calls': 'x', 'tottime': 0.0, 'cumtime': 0.0},
            {'func': 'neg.py:1(h)', 'calls': 1, 'tottime': -1, 'cumtime': 0.0}]})
        parsed = _parse_profile(output)
        self.assertEqual(parsed['tests'], 0)
        self.assertEqual([r['func'] for r in parsed['functions']], ['ok.py:1(f)'])

    def test_driver_draft_injected_and_output_parsed(self):
        workspace = Mock()
        workspace.read = Mock(return_value=None)
        marker_line = PROFILE_MARKER + json.dumps(
            {'tests': 1, 'functions': [
                {'func': 'mod.py:1(f)', 'calls': 1, 'tottime': 0.0, 'cumtime': 0.001}]})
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
            result = run_profile(workspace)
        drafts = captured['drafts']
        self.assertIn('grove_profile_driver.py', drafts)
        before, after = drafts['grove_profile_driver.py']
        self.assertIsNone(before)
        self.assertIn('GROVE_PROFILE_JSON', after)
        self.assertIn('grove_profile_driver.py', captured['invocation'])
        self.assertEqual(result['profile']['functions'][0]['func'], 'mod.py:1(f)')


class ProfileDashboardTests(unittest.TestCase):
    def test_code_profile_action_dispatches(self):
        from dashboard_coding import handle_coding
        workspace = Mock(root=Path('/project'))
        with patch('code_runner.run_profile', return_value={'profile': {'tests': 0, 'functions': []}}) as run:
            result = handle_coding({'session': 's', 'action': 'codeProfile'},
                                   code_workspace=workspace, bot=Mock(), preview=False)
        run.assert_called_once_with(workspace)
        self.assertEqual(result['profile']['tests'], 0)


if __name__ == '__main__':
    unittest.main()
