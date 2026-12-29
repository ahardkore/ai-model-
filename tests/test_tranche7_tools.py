"""Foundation tranche 7: PPTX/ODT (#102), property-based checking (#28),
notebook export (#109), histogram/box charts (#116)."""
import io
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import xml.etree.ElementTree as ET
import zipfile

import charts
import msgpack_codec
import nbgen
import odtgen
import pptxgen
import proptest


class PptxGenTests(unittest.TestCase):
    SLIDES = [{'title': 'Plan & <Goals>', 'bullets': ['First <step>', 'Second']},
              'Title only', {'title': 'Empty body', 'bullets': []}]

    def test_minimal_archive_and_slides(self):
        data = pptxgen.build_pptx(self.SLIDES)
        archive = zipfile.ZipFile(io.BytesIO(data))
        names = archive.namelist()
        for required in ('[Content_Types].xml', 'ppt/presentation.xml',
                         'ppt/slideMasters/slideMaster1.xml',
                         'ppt/slideLayouts/slideLayout1.xml',
                         'ppt/theme/theme1.xml', 'ppt/slides/slide1.xml',
                         'ppt/slides/slide3.xml'):
            self.assertIn(required, names)
        for name in names:
            ET.fromstring(archive.read(name))
        slide = archive.read('ppt/slides/slide1.xml').decode('utf-8')
        self.assertIn('Plan &amp; &lt;Goals&gt;', slide)
        self.assertIn('First &lt;step&gt;', slide)
        self.assertIn('type="title"', slide)
        self.assertIn('type="body"', slide)
        content_types = archive.read('[Content_Types].xml').decode('utf-8')
        self.assertEqual(content_types.count('presentationml.slide+xml'), 3)

    def test_output_is_deterministic(self):
        self.assertEqual(pptxgen.build_pptx(self.SLIDES), pptxgen.build_pptx(self.SLIDES))

    def test_bad_slides_rejected(self):
        for bad in ([], 'x', [{'title': 3}], [{'bullets': 'x'}],
                    [{'title': 't', 'bullets': [1]}],
                    [{'title': 't'}] * (pptxgen.MAX_SLIDES + 1),
                    [{'title': 't' * (pptxgen.MAX_TEXT_CHARS + 1)}],
                    [{'title': 't', 'bullets': ['b'] * (pptxgen.MAX_BULLETS + 1)}]):
            with self.subTest(bad=repr(bad)[:40]), self.assertRaises(ValueError):
                pptxgen.build_pptx(bad)

    def test_write_pptx_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'deck.pptx'
            record = pptxgen.write_pptx(target, self.SLIDES)
            self.assertEqual(record['name'], 'deck.pptx')
            self.assertEqual(record['slides'], 3)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class OdtGenTests(unittest.TestCase):
    TEXT = "Intro & <stuff>.\n\n# Heading One\nBody.\n\n## Sub\nEnd."

    def test_minimal_archive_and_content(self):
        data = odtgen.build_odt(self.TEXT, 'My Doc')
        archive = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(archive.namelist(),
                         ['mimetype', 'META-INF/manifest.xml', 'meta.xml', 'content.xml'])
        self.assertEqual(archive.getinfo('mimetype').compress_type, zipfile.ZIP_STORED)
        self.assertEqual(archive.read('mimetype'),
                         b'application/vnd.oasis.opendocument.text')
        for name in archive.namelist()[1:]:
            ET.fromstring(archive.read(name))
        content = archive.read('content.xml').decode('utf-8')
        self.assertIn('Intro &amp; &lt;stuff&gt;', content)
        self.assertIn('text:outline-level="1"', content)
        self.assertIn('text:outline-level="2"', content)
        self.assertIn('<dc:title>My Doc</dc:title>',
                      archive.read('meta.xml').decode('utf-8'))

    def test_output_is_deterministic(self):
        self.assertEqual(odtgen.build_odt(self.TEXT), odtgen.build_odt(self.TEXT))

    def test_oversized_rejected(self):
        with self.assertRaises(ValueError):
            odtgen.build_odt('x' * (odtgen.MAX_TEXT_CHARS + 1))

    def test_write_odt_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'doc.odt'
            record = odtgen.write_odt(target, self.TEXT)
            self.assertEqual(record['name'], 'doc.odt')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class NotebookGenTests(unittest.TestCase):
    CELLS = ['# Title', {'type': 'code', 'source': 'print(1)'},
             {'type': 'markdown', 'source': 'notes'}]

    def test_nbformat_document(self):
        notebook = json.loads(nbgen.build_notebook(self.CELLS))
        self.assertEqual(notebook['nbformat'], 4)
        self.assertEqual(len(notebook['cells']), 3)
        self.assertEqual(notebook['cells'][0]['cell_type'], 'markdown')
        code = notebook['cells'][1]
        self.assertEqual(code['cell_type'], 'code')
        self.assertIsNone(code['execution_count'])  # never fabricated
        self.assertEqual(code['outputs'], [])
        ids = [cell['id'] for cell in notebook['cells']]
        self.assertEqual(len(set(ids)), 3)

    def test_output_is_deterministic(self):
        self.assertEqual(nbgen.build_notebook(self.CELLS),
                         nbgen.build_notebook(self.CELLS))

    def test_bad_cells_rejected(self):
        for bad in ([], 'x', [{'type': 'raw', 'source': 'x'}], [{'source': 3}], [3],
                    [{'source': 'x' * (nbgen.MAX_CELL_CHARS + 1)}]):
            with self.subTest(bad=repr(bad)[:40]), self.assertRaises(ValueError):
                nbgen.build_notebook(bad)

    def test_write_notebook_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'analysis.ipynb'
            record = nbgen.write_notebook(target, self.CELLS)
            self.assertEqual(record['name'], 'analysis.ipynb')
            self.assertEqual(record['cells'], 3)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            json.loads(target.read_text(encoding='utf-8'))


class ChartExtensionTests(unittest.TestCase):
    def test_histogram_renders_bins(self):
        svg = charts.build_svg({'type': 'histogram', 'title': 'Scores',
                                'values': [1, 1, 2, 3, 3, 3, 9], 'bins': 4})
        ET.fromstring(svg)
        self.assertEqual(svg.count('class="bar"'), 4)

    def test_histogram_constant_values(self):
        svg = charts.build_svg({'type': 'histogram', 'values': [5, 5, 5], 'bins': 3})
        ET.fromstring(svg)
        self.assertEqual(svg.count('class="bar"'), 3)

    def test_histogram_rejects_bad_bins_and_labels(self):
        for bad in ({'type': 'histogram', 'values': [1], 'bins': 0},
                    {'type': 'histogram', 'values': [1], 'bins': 51},
                    {'type': 'histogram', 'values': [1], 'bins': 'x'},
                    {'type': 'histogram', 'values': [1], 'labels': ['a']}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                charts.build_svg(bad)

    def test_box_plot_with_and_without_outliers(self):
        svg = charts.build_svg({'type': 'box', 'title': 'Spread',
                                'values': [1, 2, 3, 4, 5, 6, 7, 8, 100]})
        ET.fromstring(svg)
        self.assertIn('class="box"', svg)
        self.assertIn('class="outlier"', svg)
        tight = charts.build_svg({'type': 'box', 'values': [5, 5, 5]})
        ET.fromstring(tight)
        self.assertIn('class="box"', tight)
        self.assertNotIn('outlier', tight)

    def test_box_rejects_bad_values(self):
        for bad in ({'type': 'box', 'values': []},
                    {'type': 'box', 'values': [float('nan')]},
                    {'type': 'box', 'values': [1], 'labels': ['a']}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                charts.build_svg(bad)


class PropTestTests(unittest.TestCase):
    def test_integer_property_shrinks_to_boundary(self):
        result = proptest.check(proptest.integers(0, 100), lambda v: v < 50,
                                iterations=100)
        self.assertFalse(result['ok'])
        self.assertEqual(result['shrunk'], 50)

    def test_text_property_shrinks(self):
        result = proptest.check(proptest.texts('ab', 12), lambda s: 'b' not in s,
                                iterations=100)
        self.assertFalse(result['ok'])
        self.assertEqual(result['shrunk'], 'b')

    def test_list_property_shrinks(self):
        result = proptest.check(proptest.lists_of(proptest.integers(0, 9), 8),
                                lambda xs: sum(xs) < 10, iterations=200)
        self.assertFalse(result['ok'])
        self.assertGreaterEqual(sum(result['shrunk']), 10)
        self.assertLessEqual(len(result['shrunk']), 2)

    def test_exception_counts_as_failure_and_shrinks_to_zero(self):
        result = proptest.check(proptest.integers(0, 20), lambda v: 10 // v > 0,
                                iterations=100)
        self.assertFalse(result['ok'])
        self.assertEqual(result['shrunk'], 0)

    def test_passing_property_runs_all_iterations(self):
        result = proptest.check(proptest.integers(-100, 100),
                                lambda v: -100 <= v <= 100, iterations=50)
        self.assertTrue(result['ok'])
        self.assertEqual(result['iterations_run'], 50)
        self.assertIsNone(result['shrunk'])

    def test_deterministic_per_seed(self):
        first = proptest.check(proptest.integers(0, 10 ** 6), lambda v: v < 5,
                               seed=42, iterations=50)
        second = proptest.check(proptest.integers(0, 10 ** 6), lambda v: v < 5,
                                seed=42, iterations=50)
        self.assertEqual(first, second)

    def test_real_property_msgpack_round_trip(self):
        strategy = proptest.lists_of(
            proptest.sampled([None, True, 3, 2.5, 'x', -7]), 6)
        result = proptest.check(
            strategy,
            lambda xs: msgpack_codec.loads(msgpack_codec.dumps(xs)) == xs,
            iterations=100)
        self.assertTrue(result['ok'], result)

    def test_invalid_arguments_rejected(self):
        with self.assertRaises(ValueError):
            proptest.check(proptest.integers(0, 1), None)
        with self.assertRaises(ValueError):
            proptest.check(proptest.integers(0, 1), lambda v: True, iterations=0)
        with self.assertRaises(ValueError):
            proptest.integers(5, 1)


class ArtifactDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.workspace = SimpleNamespace(root=Path(self.temp.name))
        self.bot = Mock()

    def tearDown(self):
        self.temp.cleanup()

    def test_pptx_odt_notebook_actions(self):
        from dashboard_coding import handle_coding
        record = handle_coding(
            {'session': 't7', 'action': 'pptxWrite', 'name': 'deck.pptx',
             'text': json.dumps([{'title': 'Plan', 'bullets': ['Step']}])},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/deck.pptx')
        self.assertEqual(record['slides'], 1)
        record = handle_coding(
            {'session': 't7', 'action': 'odtWrite', 'name': 'doc',
             'text': '# Head\nBody.'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/doc.odt')
        record = handle_coding(
            {'session': 't7', 'action': 'notebookWrite', 'name': 'nb.ipynb',
             'text': json.dumps([{'type': 'code', 'source': 'print(1)'}])},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/nb.ipynb')
        self.assertEqual(record['cells'], 1)

    def test_pptx_write_rejects_bad_json(self):
        from dashboard_coding import handle_coding
        with self.assertRaises(ValueError):
            handle_coding({'session': 't7', 'action': 'pptxWrite',
                           'name': 'd', 'text': 'not json'},
                          code_workspace=self.workspace, bot=self.bot, preview=False)


if __name__ == '__main__':
    unittest.main()
