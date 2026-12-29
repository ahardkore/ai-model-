"""Foundation tranche 8: doc generation (#37), Markdown→HTML (#103),
PNG synthesis (#106), WAV synthesis (#107), lint fixes (#45),
semantic diffing (#48)."""
import ast
import binascii
import io
import json
from pathlib import Path
import stat
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import wave
import zlib

import astdiff
import code_lint
import docgen
import mdhtml
import pnggen
import wavgen


class DocGenTests(unittest.TestCase):
    SOURCE = ('"""Module docs."""\nimport os\n\n'
              'def helper(a, b=2) -> int:\n    """Add things."""\n    return a + b\n\n'
              'class Widget(Base):\n    """A widget."""\n\n'
              "    def draw(self, color='red'):\n        return color\n")

    def test_markdown_reference(self):
        rendered = docgen.build_doc_markdown(self.SOURCE, 'widget.py')
        self.assertIn('# widget.py', rendered)
        self.assertIn('Module docs.', rendered)
        self.assertIn('helper(a, b=2) -> int', rendered)
        self.assertIn('Add things.', rendered)
        self.assertIn('Widget(Base)', rendered)
        self.assertIn("draw(self, color='red')", rendered)
        self.assertIn('_(no docstring)_', rendered)

    def test_output_is_deterministic(self):
        self.assertEqual(docgen.build_doc_markdown(self.SOURCE),
                         docgen.build_doc_markdown(self.SOURCE))

    def test_empty_module(self):
        rendered = docgen.build_doc_markdown('x = 1\n')
        self.assertIn('No top-level functions or classes', rendered)

    def test_unparseable_source_rejected(self):
        with self.assertRaises(ValueError):
            docgen.build_doc_markdown('def broken(:\n')

    def test_write_doc_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'api.md'
            record = docgen.write_doc(target, self.SOURCE, 'widget.py')
            self.assertEqual(record['name'], 'api.md')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class MdHtmlTests(unittest.TestCase):
    SOURCE = ('# Title & <script>alert(1)</script>\n\n'
              'Some **bold** and *italic* and `code <x>` text.\n\n'
              '- one\n- two **b**\n\n'
              '1. first\n2. second\n\n'
              '> quoted words\n\n'
              '```python\nprint("<hi> & bye")\n```\n\n'
              '[good](https://example.com/?a=1&b=2) and [bad](javascript:alert) and [rel](/docs)\n\n'
              '---\n\nFinal para.')

    def test_rendering_and_escaping(self):
        html = mdhtml.build_html(self.SOURCE, 'My <Title>')
        self.assertTrue(html.startswith('<!DOCTYPE html>'))
        self.assertNotIn('<script>alert', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('<strong>bold</strong>', html)
        self.assertIn('<em>italic</em>', html)
        self.assertIn('<code>code &lt;x&gt;</code>', html)
        self.assertIn('<h1>', html)
        self.assertIn('<ul>', html)
        self.assertIn('<ol>', html)
        self.assertIn('<blockquote>', html)
        self.assertIn('<pre><code class="language-python">', html)
        self.assertIn('&lt;hi&gt;', html)
        self.assertIn('href="https://example.com/?a=1&amp;b=2"', html)
        self.assertNotIn('javascript:', html)
        self.assertIn('href="/docs"', html)
        self.assertIn('<hr>', html)
        self.assertIn('<title>My &lt;Title&gt;</title>', html)

    def test_unclosed_fence_still_renders(self):
        html = mdhtml.build_html('```\ncode forever')
        self.assertIn('<pre><code>code forever</code></pre>', html)

    def test_oversized_rejected(self):
        with self.assertRaises(ValueError):
            mdhtml.build_html('x' * (mdhtml.MAX_TEXT_CHARS + 1))

    def test_write_html_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'page.html'
            record = mdhtml.write_html(target, self.SOURCE)
            self.assertEqual(record['name'], 'page.html')
            self.assertGreaterEqual(record['headings'], 1)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


def _png_chunks(data):
    chunks = []
    pos = 8
    while pos < len(data):
        length = struct.unpack('>I', data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        crc = struct.unpack('>I', data[pos + 8 + length:pos + 12 + length])[0]
        chunks.append((tag, payload, crc == binascii.crc32(tag + payload) & 0xFFFFFFFF))
        pos += 12 + length
    return chunks


class PngGenTests(unittest.TestCase):
    def test_valid_png_structure(self):
        data = pnggen.pattern_png({'width': 32, 'height': 16, 'pattern': 'checker',
                                   'color': [255, 0, 0], 'color2': [0, 0, 255], 'cell': 8})
        self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))
        chunks = _png_chunks(data)
        self.assertEqual([tag for tag, _p, _c in chunks], [b'IHDR', b'IDAT', b'IEND'])
        self.assertTrue(all(ok for _t, _p, ok in chunks))
        width, height = struct.unpack('>II', chunks[0][1][:8])
        self.assertEqual((width, height), (32, 16))
        raw = zlib.decompress(chunks[1][1])
        self.assertEqual(len(raw), 16 * (1 + 32 * 3))
        # first pixel red (255,0,0), pixel at x=8 blue (0,0,255)
        self.assertEqual(raw[1:4], bytes((255, 0, 0)))
        self.assertEqual(raw[1 + 8 * 3:1 + 8 * 3 + 3], bytes((0, 0, 255)))

    def test_patterns_render(self):
        for pattern in ('solid', 'checker', 'stripes', 'gradient'):
            with self.subTest(pattern=pattern):
                data = pnggen.pattern_png({'width': 8, 'height': 8, 'pattern': pattern})
                self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))

    def test_output_is_deterministic(self):
        spec = {'width': 16, 'height': 16, 'pattern': 'gradient'}
        self.assertEqual(pnggen.pattern_png(spec), pnggen.pattern_png(spec))

    def test_bad_specs_rejected(self):
        for bad in ({'width': 0}, {'height': -1}, {'pattern': 'nope'},
                    {'color': [256, 0, 0]}, {'color': [True, 0, 0]},
                    {'color': [0, 0]}, {'cell': 0},
                    {'width': pnggen.MAX_DIMENSION, 'height': pnggen.MAX_DIMENSION}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pnggen.pattern_png(bad)

    def test_write_png_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'img.png'
            record = pnggen.write_png(target, {'width': 8, 'height': 8, 'pattern': 'stripes'})
            self.assertEqual(record['name'], 'img.png')
            self.assertEqual(record['pattern'], 'stripes')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class WavGenTests(unittest.TestCase):
    NOTES = [{'freq': 440, 'duration': 0.25}, {'rest': True, 'duration': 0.125},
             {'freq': 220, 'duration': 0.25, 'wave': 'square', 'volume': 0.25}]

    def test_valid_wav_structure(self):
        data = wavgen.build_wav(self.NOTES)
        self.assertEqual(data[:4], b'RIFF')
        self.assertEqual(data[8:12], b'WAVE')
        with wave.open(io.BytesIO(data)) as out:
            self.assertEqual(out.getframerate(), 8000)
            self.assertEqual(out.getnchannels(), 1)
            self.assertEqual(out.getsampwidth(), 2)
            self.assertEqual(out.getnframes(), int(0.625 * 8000))
            frames = out.readframes(out.getnframes())
        # the rest segment (samples 2000..2999) is silent
        samples = struct.unpack('<%dh' % (len(frames) // 2), frames)
        self.assertTrue(all(value == 0 for value in samples[2000:3000]))
        self.assertTrue(any(value != 0 for value in samples[:2000]))

    def test_output_is_deterministic(self):
        self.assertEqual(wavgen.build_wav(self.NOTES), wavgen.build_wav(self.NOTES))

    def test_bad_notes_rejected(self):
        for bad in ([], [{'freq': 0}], [{'freq': 99999}], [{'duration': 0}],
                    [{'wave': 'sawtooth'}], [{'volume': 2}],
                    [{'freq': 440, 'duration': 11}], 'notes'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                wavgen.build_wav(bad)

    def test_write_wav_record_and_mode(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / 'tone.wav'
            record = wavgen.write_wav(target, self.NOTES)
            self.assertEqual(record['name'], 'tone.wav')
            self.assertEqual(record['seconds'], 0.625)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class SuggestFixesTests(unittest.TestCase):
    def test_unused_import_removed_and_bare_except_fixed(self):
        source = ("import os\nimport sys\nx = sys.argv\n\n"
                  "try:\n    risky()\nexcept:\n    pass\n")
        fixed, applied = code_lint.suggest_fixes(source)
        ast.parse(fixed)
        self.assertNotIn('import os', fixed)
        self.assertIn('import sys', fixed)
        self.assertIn('except Exception:', fixed)
        self.assertEqual({item['rule'] for item in applied},
                         {'unused-import', 'bare-except'})

    def test_from_import_single_alias_removed(self):
        source = "from pathlib import Path\nimport json\ndata = json.dumps({})\n"
        fixed, applied = code_lint.suggest_fixes(source)
        self.assertNotIn('from pathlib import Path', fixed)
        self.assertIn('import json', fixed)
        self.assertEqual([item['detail'] for item in applied], ['Path'])

    def test_multi_alias_import_left_alone(self):
        source = "import os, sys\nx = 1\n"
        fixed, applied = code_lint.suggest_fixes(source)
        self.assertEqual(fixed, source)
        self.assertEqual(applied, [])

    def test_unparseable_source_unchanged(self):
        source = "def broken(:\n"
        fixed, applied = code_lint.suggest_fixes(source)
        self.assertEqual(fixed, source)
        self.assertEqual(applied, [])

    def test_result_always_parses_when_applied(self):
        samples = [
            "import os\nx = 1\n",
            "try:\n    pass\nexcept:\n    pass\n",
            "import os\ntry:\n    pass\nexcept:\n    y = 1\n",
        ]
        for source in samples:
            fixed, applied = code_lint.suggest_fixes(source)
            if applied:
                ast.parse(fixed)


class AstDiffTests(unittest.TestCase):
    BEFORE = ("import os\n\ndef load():\n    return 1\n\n"
              "def drop():\n    return 2\n\nclass Cfg:\n    pass\n")
    AFTER = ("import json\n\ndef load():\n    return 3\n\n"
             "def new_fn():\n    return 4\n\nclass Cfg:\n    def get(self):\n        return 1\n")

    def test_semantic_summary(self):
        summary = astdiff.summarize(self.BEFORE, self.AFTER)
        self.assertEqual(summary['changed_functions'], ['load'])
        self.assertEqual(summary['removed_functions'], ['drop'])
        self.assertEqual(summary['added_functions'], ['Cfg.get', 'new_fn'])
        self.assertEqual(summary['changed_classes'], ['Cfg'])
        self.assertEqual(summary['imports_added'], ['json'])
        self.assertEqual(summary['imports_removed'], ['os'])

    def test_identical_sources(self):
        summary = astdiff.summarize(self.BEFORE, self.BEFORE)
        self.assertEqual(summary['added_functions'], [])
        self.assertEqual(summary['changed_functions'], [])
        self.assertEqual(astdiff.format_summary(summary), ['No semantic changes.'])

    def test_format_summary_lines(self):
        lines = astdiff.format_summary(astdiff.summarize(self.BEFORE, self.AFTER))
        self.assertIn('changed function: load', lines)
        self.assertIn('removed function: drop', lines)

    def test_unparseable_rejected(self):
        with self.assertRaises(ValueError):
            astdiff.summarize('def broken(:', self.AFTER)


class ArtifactDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.workspace = SimpleNamespace(root=Path(self.temp.name))
        self.bot = Mock()

    def tearDown(self):
        self.temp.cleanup()

    def test_doc_md_png_wav_actions(self):
        from dashboard_coding import handle_coding
        record = handle_coding(
            {'session': 't8', 'action': 'docWrite', 'name': 'api',
             'text': 'def f(x):\n    """Docs."""\n    return x\n'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/api.md')
        record = handle_coding(
            {'session': 't8', 'action': 'mdWrite', 'name': 'page',
             'text': '# Hi\n\nText.'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/page.html')
        record = handle_coding(
            {'session': 't8', 'action': 'pngWrite', 'name': 'img.png',
             'text': json.dumps({'width': 8, 'height': 8, 'pattern': 'solid'})},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/img.png')
        record = handle_coding(
            {'session': 't8', 'action': 'wavWrite', 'name': 'tone.wav',
             'text': json.dumps([{'freq': 440, 'duration': 0.1}])},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertEqual(record['path'], 'artifacts/tone.wav')


if __name__ == '__main__':
    unittest.main()
