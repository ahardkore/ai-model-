"""Foundation tranche 2: SVG charts (#110) and DOCX writing (#102)."""
import hashlib
import io
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET
import zipfile

import charts
import docxgen

W_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


class ChartsTests(unittest.TestCase):
    def test_bar_chart_renders_and_escapes(self):
        svg = charts.build_svg({'type': 'bar', 'title': 'Sales <Q1>',
                                'labels': ['A&B', 'B'], 'values': [3, 7]})
        self.assertTrue(svg.startswith('<svg'))
        self.assertIn('Sales &lt;Q1&gt;', svg)
        self.assertIn('A&amp;B', svg)
        self.assertEqual(svg.count('class="bar"'), 2)
        ET.fromstring(svg)

    def test_line_and_scatter_charts(self):
        line = charts.build_svg({'type': 'line', 'values': [1, 4, 2]})
        self.assertIn('<polyline', line)
        self.assertEqual(line.count('<circle'), 3)
        ET.fromstring(line)
        scatter = charts.build_svg({'type': 'scatter',
                                    'points': [[1, 2], [3, 9], [5, 4]]})
        self.assertEqual(scatter.count('<circle'), 3)
        ET.fromstring(scatter)

    def test_output_is_deterministic(self):
        spec = {'type': 'bar', 'title': 'T', 'values': [1, 2, 3]}
        self.assertEqual(charts.build_svg(spec), charts.build_svg(spec))

    def test_invalid_specs_rejected(self):
        for spec in ({'type': 'radar', 'values': [1]},
                     {'type': 'bar', 'values': []},
                     {'type': 'bar', 'values': [float('nan')]},
                     {'type': 'bar', 'values': [float('inf')]},
                     {'type': 'bar', 'values': [True]},
                     {'type': 'bar', 'values': [1] * (charts.MAX_POINTS + 1)},
                     {'type': 'bar', 'labels': ['a'], 'values': [1, 2]},
                     {'type': 'line', 'values': ['x']},
                     {'type': 'scatter', 'points': [[1]]},
                     {'type': 'scatter', 'points': []},
                     'not-a-dict'):
            with self.assertRaises(ValueError, msg=repr(spec)):
                charts.build_svg(spec)

    def test_write_svg_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'nested' / 'chart.svg'
            record = charts.write_svg(target, {'type': 'line', 'values': [5, 1]})
            data = target.read_bytes()
            self.assertEqual(record['name'], 'chart.svg')
            self.assertEqual(record['size'], len(data))
            self.assertEqual(record['sha256'], hashlib.sha256(data).hexdigest())
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class DocxGenTests(unittest.TestCase):
    def test_minimal_archive_and_document(self):
        text = 'Hello (world)\n\nSecond & <line>'
        data = docxgen.build_docx(text, 'My Title')
        archive = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(archive.namelist(),
                         ['[Content_Types].xml', '_rels/.rels', 'word/document.xml'])
        for name in archive.namelist():
            ET.fromstring(archive.read(name))
        document = archive.read('word/document.xml').decode('utf-8')
        self.assertIn('Second &amp; &lt;line&gt;', document)
        self.assertIn('<w:b/>', document)
        root = ET.fromstring(document)
        texts = [node.text for node in root.iter(W_NS + 't')]
        self.assertEqual(texts[0], 'My Title')
        self.assertIn('Second & <line>', texts)

    def test_output_is_deterministic(self):
        self.assertEqual(docxgen.build_docx('a\nb', 'T'),
                         docxgen.build_docx('a\nb', 'T'))

    def test_oversized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            docxgen.build_docx('x' * (docxgen.MAX_TEXT_CHARS + 1))
        with self.assertRaises(ValueError):
            docxgen.build_docx('\n'.join(['x'] * (docxgen.MAX_PARAGRAPHS + 1)))

    def test_write_docx_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'doc.docx'
            record = docxgen.write_docx(target, 'Body text', 'Title')
            data = target.read_bytes()
            self.assertEqual(record['name'], 'doc.docx')
            self.assertEqual(record['sha256'], hashlib.sha256(data).hexdigest())
            self.assertGreaterEqual(record['paragraphs'], 2)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            zipfile.ZipFile(io.BytesIO(data))


class DashboardFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.workspace = SimpleNamespace(root=Path(self.temp.name))
        self.bot = SimpleNamespace(cfg={})

    def tearDown(self):
        self.temp.cleanup()

    def test_chart_write_action(self):
        from dashboard_coding import handle_coding
        spec = json.dumps({'type': 'bar', 'title': 'Sales',
                           'labels': ['Q1', 'Q2'], 'values': [3, 7]})
        record = handle_coding(
            {'session': 'ag-test', 'action': 'chartWrite',
             'name': 'sales', 'text': spec},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        landed = Path(self.temp.name) / 'artifacts' / 'sales.svg'
        self.assertTrue(landed.read_bytes().startswith(b'<svg'))
        self.assertEqual(record['path'], 'artifacts/sales.svg')

    def test_chart_write_rejects_bad_json(self):
        from dashboard_coding import handle_coding
        with self.assertRaises(ValueError):
            handle_coding(
                {'session': 'ag-test', 'action': 'chartWrite',
                 'name': 'sales', 'text': 'not json'},
                code_workspace=self.workspace, bot=self.bot, preview=False)

    def test_docx_write_action(self):
        from dashboard_coding import handle_coding
        record = handle_coding(
            {'session': 'ag-test', 'action': 'docxWrite',
             'name': 'notes.docx', 'text': 'Hello (dashboard)'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        landed = Path(self.temp.name) / 'artifacts' / 'notes.docx'
        self.assertEqual(record['path'], 'artifacts/notes.docx')
        names = zipfile.ZipFile(io.BytesIO(landed.read_bytes())).namelist()
        self.assertEqual(names,
                         ['[Content_Types].xml', '_rels/.rels', 'word/document.xml'])


if __name__ == '__main__':
    unittest.main()
