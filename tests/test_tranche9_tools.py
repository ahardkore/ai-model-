"""Foundation tranche 9: conversion pipeline (#119), AST rename (#32),
dependency pins (#30), build files (#42), pie/donut charts (#105),
safe templates (#120)."""
import ast
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import xml.etree.ElementTree as ET

import buildgen
import charts
import format_convert as convert
import depcheck
import refactor
import templates


class ConvertTests(unittest.TestCase):
    def test_text_formats(self):
        for target, suffix in (('pdf', '.pdf'), ('docx', '.docx'), ('epub', '.epub'),
                               ('odt', '.odt'), ('html', '.html'), ('txt', '.txt')):
            with self.subTest(target=target):
                data, got_suffix = convert.convert('Hello <world>\nLine 2', target)
                self.assertEqual(got_suffix, suffix)
                self.assertIsInstance(data, bytes)
                self.assertTrue(data)

    def test_structured_formats(self):
        cases = (('xlsx', '[["a", 1]]', '.xlsx'),
                 ('pptx', '[{"title": "T", "bullets": ["b"]}]', '.pptx'),
                 ('png', '{"width": 8, "height": 8, "pattern": "solid"}', '.png'),
                 ('wav', '[{"freq": 440, "duration": 0.1}]', '.wav'),
                 ('ipynb', '["# Title"]', '.ipynb'))
        for target, text, suffix in cases:
            with self.subTest(target=target):
                data, got_suffix = convert.convert(text, target)
                self.assertEqual(got_suffix, suffix)
                self.assertTrue(data)

    def test_bad_inputs_rejected(self):
        for text, target in (('x', 'zip'), ('{bad json', 'xlsx'), (3, 'pdf'),
                             ('x' * (convert.MAX_TEXT_CHARS + 1), 'txt')):
            with self.subTest(target=target), self.assertRaises(ValueError):
                convert.convert(text, target)

    def test_write_convert_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'out.pdf'
            record = convert.write_convert(target, 'Hello', 'pdf')
            self.assertEqual(record['format'], 'pdf')
            self.assertEqual(record['suffix'], '.pdf')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class RefactorTests(unittest.TestCase):
    SOURCE = ('def helper(a):\n    return a + 1\n\n'
              'def use():\n    return helper(2)\n')

    def test_rename_top_level_and_references(self):
        renamed = refactor.rename_top_level(self.SOURCE, 'helper', 'assist')
        ast.parse(renamed)
        self.assertIn('def assist(a):', renamed)
        self.assertIn('assist(2)', renamed)
        self.assertNotIn('helper', renamed)

    def test_class_rename(self):
        source = 'class Widget:\n    pass\n\nw = Widget()\n'
        renamed = refactor.rename_top_level(source, 'Widget', 'Gadget')
        ast.parse(renamed)
        self.assertIn('class Gadget:', renamed)
        self.assertIn('w = Gadget()', renamed)

    def test_refusals(self):
        cases = [
            (self.SOURCE, 'missing', 'assist'),                 # no such top-level
            (self.SOURCE, 'helper', 'use'),                     # new name taken
            ('def f(f):\n    return f\n', 'f', 'g'),            # parameter shadows
            ('def f():\n    def f():\n        return 1\n    return f()\n', 'f', 'g'),
            ('def f():\n    global f\n    return 1\n', 'f', 'g'),
            ('import os\ndef f():\n    return os.getcwd()\n', 'f', 'os'),
            (self.SOURCE, 'helper', 'class'),                   # keyword
            (self.SOURCE, 'helper', 'helper'),                  # same name
            ('def broken(:\n', 'f', 'g'),                       # unparseable
        ]
        for source, old, new in cases:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                refactor.rename_top_level(source, old, new)


class DepcheckTests(unittest.TestCase):
    TEXT = ('# comment\nrequests>=2.0\nflask==2.0.1\nnumpy\nmissing-pkg>=1.0\n'
            'oldpkg<1.0\nweird~=1.4\nextra-pkg[fast,socks]>=1.0; python_version>"3.8"\n')

    def setUp(self):
        self.installed = {'requests': '2.31.0', 'flask': '2.0.1', 'numpy': '1.26',
                          'oldpkg': '2.0', 'weird': '1.9', 'extra-pkg': '1.5'}

    def test_statuses(self):
        report = depcheck.check_requirements(self.TEXT, self.installed)
        by_name = {row['name']: row['status'] for row in report['requirements']}
        self.assertEqual(by_name['requests'], 'satisfied')
        self.assertEqual(by_name['flask'], 'satisfied')
        self.assertEqual(by_name['numpy'], 'unpinned')
        self.assertEqual(by_name['missing-pkg'], 'missing')
        self.assertEqual(by_name['oldpkg'], 'mismatch')
        self.assertEqual(by_name['weird'], 'satisfied')
        self.assertEqual(by_name['extra-pkg'], 'satisfied')
        summary = report['summary']
        self.assertEqual(summary['total'], 7)
        self.assertEqual(summary['satisfied'] + summary['missing']
                         + summary['mismatch'] + summary['unpinned'], 7)

    def test_extras_and_marker_recorded(self):
        report = depcheck.check_requirements(self.TEXT, self.installed)
        row = next(r for r in report['requirements'] if r['name'] == 'extra-pkg')
        self.assertEqual(row['extras'], ['fast', 'socks'])
        self.assertIn('python_version', row['marker'])

    def test_invalid_lines(self):
        report = depcheck.check_requirements('badline!!!\n-r other.txt\n', {})
        self.assertEqual(report['summary']['invalid'], 2)

    def test_name_normalization(self):
        report = depcheck.check_requirements('My_Pkg>=1.0\n', {'my-pkg': '1.2'})
        self.assertEqual(report['requirements'][0]['status'], 'satisfied')

    def test_compatible_release_bounds(self):
        report = depcheck.check_requirements('pkg~=1.4.2\n', {'pkg': '1.5.0'})
        self.assertEqual(report['requirements'][0]['status'], 'mismatch')
        report = depcheck.check_requirements('pkg~=1.4.2\n', {'pkg': '1.4.9'})
        self.assertEqual(report['requirements'][0]['status'], 'satisfied')


class BuildGenTests(unittest.TestCase):
    def test_pyproject(self):
        rendered = buildgen.generate(
            {'name': 'my-tool', 'version': '1.2.0', 'description': 'Tools',
             'requires_python': '>=3.11', 'dependencies': ['requests>=2.0'],
             'optional_dependencies': {'dev': ['pytest']},
             'scripts': {'mytool': 'my_tool.cli:main'}}, 'pyproject')
        self.assertIn('[build-system]', rendered)
        self.assertIn('name = "my-tool"', rendered)
        self.assertIn('dependencies = ["requests>=2.0"]', rendered)
        self.assertIn('mytool = "my_tool.cli:main"', rendered)

    def test_makefile(self):
        rendered = buildgen.generate(
            {'targets': [{'name': 'test', 'recipe': ['python3 -m unittest']},
                         {'name': 'all', 'deps': ['test'], 'recipe': ['echo done']}]},
            'makefile')
        self.assertTrue(rendered.startswith('.PHONY: test all'))
        self.assertIn('\n\tpython3 -m unittest', rendered)
        self.assertIn('all: test', rendered)

    def test_deterministic(self):
        spec = {'name': 'x-tool'}
        self.assertEqual(buildgen.generate(spec, 'pyproject'),
                         buildgen.generate(spec, 'pyproject'))

    def test_bad_specs_rejected(self):
        for spec, kind in (({'name': 'bad name!'}, 'pyproject'),
                           ({'name': 'x', 'scripts': {'c': 'nope'}}, 'pyproject'),
                           ({'name': 'x', 'dependencies': ['bad\nline']}, 'pyproject'),
                           ({'targets': []}, 'makefile'),
                           ({'targets': [{'name': 'a b'}]}, 'makefile'),
                           ({}, 'ninja')):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                buildgen.generate(spec, kind)

    def test_write_build_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'pyproject.toml'
            record = buildgen.write_build(target, {'name': 'x-tool'}, 'pyproject')
            self.assertEqual(record['kind'], 'pyproject')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class PieDonutChartTests(unittest.TestCase):
    def test_pie_and_donut_render(self):
        for kind in ('pie', 'donut'):
            with self.subTest(kind=kind):
                svg = charts.build_svg({'type': kind, 'title': 'Share',
                                        'labels': ['A', 'B', 'C'], 'values': [50, 30, 20]})
                ET.fromstring(svg)
                self.assertEqual(svg.count('<path'), 3)

    def test_full_circle_single_slice(self):
        pie = charts.build_svg({'type': 'pie', 'values': [5]})
        ET.fromstring(pie)
        self.assertIn('<circle', pie)
        donut = charts.build_svg({'type': 'donut', 'values': [5]})
        ET.fromstring(donut)
        self.assertIn('stroke-width', donut)

    def test_zero_slice_skipped(self):
        svg = charts.build_svg({'type': 'pie', 'values': [0, 10]})
        ET.fromstring(svg)
        # The 100% slice renders as a full circle; the zero slice draws nothing.
        self.assertEqual(svg.count('<path'), 0)
        self.assertEqual(svg.count('<circle'), 1)

    def test_bad_values_rejected(self):
        for bad in ({'type': 'pie', 'values': [-1, 2]}, {'type': 'donut', 'values': [0, 0]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                charts.build_svg(bad)


class TemplatesTests(unittest.TestCase):
    def test_substitution_and_filters(self):
        rendered, count = templates.render(
            'Hello {{user.name}}, you have {{n}} messages. {{raw|html}}',
            {'user': {'name': 'Ada <x>'}, 'n': 3, 'raw': '<b>'})
        self.assertEqual(rendered, 'Hello Ada <x>, you have 3 messages. &lt;b&gt;')
        self.assertEqual(count, 3)

    def test_escape_html_default(self):
        rendered, _ = templates.render('{{x}}', {'x': '<i>'}, escape_html=True)
        self.assertEqual(rendered, '&lt;i&gt;')

    def test_scalar_rendering(self):
        rendered, _ = templates.render('[{{a}}][{{b}}][{{c}}][{{d}}]',
                                       {'a': None, 'b': True, 'c': 2.5, 'd': 'text'})
        self.assertEqual(rendered, '[][true][2.5][text]')

    def test_strict_errors(self):
        for template, values in (('{{missing}}', {}), ('{{ x|upper }}', {'x': 'a'}),
                                 ('{{ x }', {'x': 1}), ('{{x}}', {'x': [1]}),
                                 ('{{x.y}}', {'x': 5})):
            with self.subTest(template=template), self.assertRaises(ValueError):
                templates.render(template, values)

    def test_write_template_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'out.txt'
            record = templates.write_template(target, 'Hi {{name}}', {'name': 'Ada'})
            self.assertEqual(record['substitutions'], 1)
            self.assertEqual(target.read_text(encoding='utf-8'), 'Hi Ada')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class ArtifactDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.workspace = SimpleNamespace(root=Path(self.temp.name))
        self.bot = Mock()

    def tearDown(self):
        self.temp.cleanup()

    def test_convert_build_template_actions(self):
        from dashboard_coding import handle_coding
        record = handle_coding(
            {'session': 't9', 'action': 'convertWrite', 'name': 'doc',
             'text': 'Hello.', 'target': 'pdf'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/doc.pdf')
        record = handle_coding(
            {'session': 't9', 'action': 'buildWrite', 'name': 'pyproject',
             'text': json.dumps({'name': 'my-tool'}), 'kind': 'pyproject'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/pyproject.toml')
        record = handle_coding(
            {'session': 't9', 'action': 'buildWrite', 'name': 'Makefile',
             'text': json.dumps({'targets': [{'name': 'test', 'recipe': ['true']}]}),
             'kind': 'makefile'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/Makefile')
        record = handle_coding(
            {'session': 't9', 'action': 'templateWrite', 'name': 'letter',
             'text': 'Dear {{name}}', 'values': json.dumps({'name': 'Ada'})},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/letter.txt')


if __name__ == '__main__':
    unittest.main()
