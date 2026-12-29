"""Seeded fuzz/property checks for Grove's own parsers (audit #28/#174).

Deterministic: one seeded ``random.Random`` drives structural mutations of
valid OpenAPI specs, chart specs, and text inputs, plus byte-level
corruption of audit/quarantine files. Invariants per target: only
``ValueError`` may escape a parser; successful output must satisfy the
target's structural contract (bounded catalogs, parseable XML, valid DOCX
zip, PDF markers, audit-chain consistency). Any other exception is a
failure. Reproduce a failure by rerunning with the same ``--seed`` (targets
run in a fixed order). Exit 0 when clean, 1 on any failure.
"""
import argparse
import io
import json
import random
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import ast as _ast
import astdiff
import audit_trail
import buildgen
import charts
import code_lint
import format_convert as _convert
import depcheck
import docgen
import docxgen
import epubgen
import mdhtml
import msgpack_codec
import nbgen
import odtgen
import openapi_tools
import pdfgen
import pnggen
import pptxgen
import quarantine_download
import refactor
import templates
import wavgen
import xlsxgen

DEFAULT_SEED = 20261229
_JUNK = [None, True, False, 0, -1, 3.14, float('inf'), float('nan'), '', 'x', 'x' * 300,
         '\x00\x01\x1f', '\ud800', 'é😀', [], {}, [[]], {'a': None}, 10 ** 30, -0.0]
_JUNK_KEYS = ('extra', '', 'xxxxx', None, 7, True)
_TEXT_JUNK = '\x00\x07\x1b<>&"\'\n\r\té😀\ud800\uffff'


class _Failure(AssertionError):
    pass


def _check(condition, case, message):
    if not condition:
        raise _Failure('%s :: case=%.300r' % (message, case))


def _mutate_obj(rng, value, depth=0):
    if depth > 4 or rng.random() < 0.18:
        return rng.choice(_JUNK)
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if rng.random() < 0.12:
                continue
            out[key] = _mutate_obj(rng, item, depth + 1)
            if rng.random() < 0.08:
                out[rng.choice(_JUNK_KEYS)] = _mutate_obj(rng, item, depth + 1)
        return out
    if isinstance(value, list):
        out = [_mutate_obj(rng, item, depth + 1) for item in value]
        if out and rng.random() < 0.25:
            out.pop(rng.randrange(len(out)))
        if rng.random() < 0.2:
            out.append(rng.choice(_JUNK))
        return out
    return rng.choice(_JUNK) if rng.random() < 0.6 else value


def _mutate_text(rng, text):
    chars = list(text)
    for _ in range(rng.randint(1, 6)):
        if not chars:
            break
        pos = rng.randrange(len(chars) + 1)
        roll = rng.random()
        if roll < 0.4 and pos < len(chars):
            chars[pos] = rng.choice(_TEXT_JUNK)
        elif roll < 0.7:
            chars.insert(pos, rng.choice(_TEXT_JUNK))
        elif pos < len(chars):
            chars.pop(pos)
    if chars and rng.random() < 0.25:
        chars = chars[:rng.randrange(len(chars) + 1)]
    return ''.join(chars)


_BASE_SPEC = {
    'openapi': '3.0.3',
    'info': {'title': 'Items', 'version': '1.0'},
    'servers': [{'url': 'https://api.example.com/v1'}],
    'paths': {
        '/items': {'get': {'operationId': 'listItems',
                           'parameters': [{'name': 'limit', 'in': 'query',
                                           'schema': {'type': 'integer'}}],
                           'responses': {'200': {'description': 'ok'}}}},
        '/items/{id}': {'delete': {'parameters': [{'name': 'id', 'in': 'path',
                                                    'required': True}],
                                    'responses': {'204': {'description': 'gone'}}}}}}


def _check_catalog(catalog, case):
    _check(isinstance(catalog, dict), case, 'catalog is not a dict')
    operations = catalog.get('operations')
    _check(isinstance(operations, list), case, 'operations is not a list')
    _check(catalog.get('count') == len(operations), case, 'count mismatch')
    _check(len(operations) <= openapi_tools.MAX_OPERATIONS, case, 'operation cap exceeded')
    for operation in operations:
        _check(isinstance(operation, dict), case, 'operation is not a dict')
        _check(len(operation.get('parameters') or []) <= 64, case, 'parameter cap exceeded')
        _check(len(operation.get('responses') or []) <= 16, case, 'response cap exceeded')


def _fuzz_openapi(rng, iteration):
    if rng.random() < 0.5:
        spec = _mutate_obj(rng, _BASE_SPEC)
        try:
            catalog = openapi_tools.extract_operations(spec)
        except ValueError:
            return repr(spec)
        _check_catalog(catalog, spec)
        return repr(spec)
    text = _mutate_text(rng, json.dumps(_BASE_SPEC))
    try:
        spec = openapi_tools.load_spec_text(text)
    except ValueError:
        return repr(text)
    try:
        catalog = openapi_tools.extract_operations(spec)
    except ValueError:
        return repr(text)
    _check_catalog(catalog, text)
    return repr(text)


_BASE_CHARTS = (
    {'type': 'bar', 'title': 'Sales', 'labels': ['Q1', 'Q2'], 'values': [3, 7]},
    {'type': 'line', 'values': [1, 4, 2, 8]},
    {'type': 'scatter', 'points': [[1, 2], [3, 9], [5, 4]]},
    {'type': 'histogram', 'values': [1, 2, 2, 3, 9], 'bins': 3},
    {'type': 'box', 'values': [1, 2, 3, 4, 100]},
    {'type': 'pie', 'labels': ['A', 'B'], 'values': [3, 1]},
    {'type': 'donut', 'values': [1, 1, 2]},
)


def _fuzz_charts(rng, iteration):
    spec = _mutate_obj(rng, rng.choice(_BASE_CHARTS))
    try:
        svg = charts.build_svg(spec)
    except ValueError:
        return repr(spec)
    _check(svg.startswith('<svg'), spec, 'chart output is not SVG')
    try:
        ET.fromstring(svg)
    except ET.ParseError as exc:
        raise _Failure('chart output does not parse: %s :: case=%.300r' % (exc, spec)) from None
    return repr(spec)


def _fuzz_docx(rng, iteration):
    text = _mutate_text(rng, 'Hello world\nSecond line & <stuff>\n\n- item')
    title = _mutate_text(rng, 'Title')
    case = (text, title)
    try:
        data = docxgen.build_docx(text, title)
    except ValueError:
        return repr(case)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        _check(archive.namelist() == ['[Content_Types].xml', '_rels/.rels', 'word/document.xml'],
               case, 'docx entries wrong')
        _check(archive.testzip() is None, case, 'docx zip corrupt')
        for name in archive.namelist():
            ET.fromstring(archive.read(name))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise _Failure('docx output invalid: %s :: case=%.300r' % (exc, case)) from None
    return repr(case)


def _fuzz_pdf(rng, iteration):
    text = _mutate_text(rng, 'Hello (world) \\ test\nSecond line')
    try:
        data = pdfgen.build_pdf(text, _mutate_text(rng, 'Title'))
    except ValueError:
        return repr(text)
    _check(data.startswith(b'%PDF-') and data.rstrip().endswith(b'%%EOF'), text, 'pdf markers missing')
    return repr(text)


def _fuzz_xlsx(rng, iteration):
    base = [['Name', 'Score', 'Ok'], ['Ada & Co', 9.5, True], ['Bob', 4, None]]
    rows = _mutate_obj(rng, base)
    case = repr(rows)[:300]
    try:
        data = xlsxgen.build_xlsx(rows)
    except ValueError:
        return case
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        _check(archive.namelist() == ['[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml',
                                      'xl/_rels/workbook.xml.rels', 'xl/worksheets/sheet1.xml'],
               case, 'xlsx entries wrong')
        _check(archive.testzip() is None, case, 'xlsx zip corrupt')
        for name in archive.namelist():
            ET.fromstring(archive.read(name))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise _Failure('xlsx output invalid: %s :: case=%s' % (exc, case)) from None
    return case


def _fuzz_epub(rng, iteration):
    text = _mutate_text(rng, 'Front matter\n\n# Chapter One\nHello & <world>.\n\n# Two\nEnd.')
    title = _mutate_text(rng, 'Title')
    case = (text, title)
    try:
        data = epubgen.build_epub(text, title)
    except ValueError:
        return repr(case)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        names = archive.namelist()
        _check(names[0] == 'mimetype' and archive.read('mimetype') == b'application/epub+zip',
               case, 'epub mimetype wrong')
        _check(archive.testzip() is None, case, 'epub zip corrupt')
        for name in names[1:]:
            ET.fromstring(archive.read(name))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise _Failure('epub output invalid: %s :: case=%.300r' % (exc, case)) from None
    return repr(case)


def _fuzz_msgpack(rng, iteration):
    base = msgpack_codec.dumps({'a': [1, 2.5, 'x', None, True], 'b': b'\x00\xff', 7: -300})
    data = bytearray(base if rng.random() < 0.7 else bytes(rng.randrange(256) for _ in range(rng.randint(0, 24))))
    for _ in range(rng.randint(1, 4)):
        if not data:
            break
        pos = rng.randrange(len(data) + 1)
        roll = rng.random()
        if roll < 0.5 and pos < len(data):
            data[pos] = rng.randrange(256)
        elif roll < 0.75:
            data.insert(pos, rng.randrange(256))
        elif pos < len(data):
            del data[pos]
    case = bytes(data)
    try:
        decoded = msgpack_codec.loads(bytes(case))
    except ValueError:
        return repr(case)
    # Anything decodable must be re-encodable (canonical form may differ).
    try:
        msgpack_codec.dumps(decoded)
    except ValueError as exc:
        raise _Failure('decoded value does not re-encode: %s :: case=%r' % (exc, case)) from None
    return repr(case)


def _fuzz_pptx(rng, iteration):
    base = [{'title': 'Plan & <Goals>', 'bullets': ['Step <one>', 'Step & two']},
            {'title': 'Second', 'bullets': []}, 'Title only']
    slides = _mutate_obj(rng, base)
    case = repr(slides)[:300]
    try:
        data = pptxgen.build_pptx(slides)
    except ValueError:
        return case
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        _check(archive.testzip() is None, case, 'pptx zip corrupt')
        slide_parts = [n for n in archive.namelist()
                       if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
        _check(len(slide_parts) == len(slides), case, 'pptx slide count mismatch')
        for name in archive.namelist():
            ET.fromstring(archive.read(name))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise _Failure('pptx output invalid: %s :: case=%s' % (exc, case)) from None
    return case


def _fuzz_odt(rng, iteration):
    text = _mutate_text(rng, 'Intro & <stuff>.\n\n# Heading\nBody text.\n\n## Sub\nEnd.')
    title = _mutate_text(rng, 'Title')
    case = (text, title)
    try:
        data = odtgen.build_odt(text, title)
    except ValueError:
        return repr(case)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        names = archive.namelist()
        _check(names[0] == 'mimetype'
               and archive.read('mimetype') == b'application/vnd.oasis.opendocument.text',
               case, 'odt mimetype wrong')
        _check(archive.testzip() is None, case, 'odt zip corrupt')
        for name in names[1:]:
            ET.fromstring(archive.read(name))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise _Failure('odt output invalid: %s :: case=%.300r' % (exc, case)) from None
    return repr(case)


def _fuzz_notebook(rng, iteration):
    base = ['# Title', {'type': 'code', 'source': 'print(1)'},
            {'type': 'markdown', 'source': 'notes & <stuff>'}]
    cells = _mutate_obj(rng, base)
    case = repr(cells)[:300]
    try:
        text = nbgen.build_notebook(cells)
    except ValueError:
        return case
    try:
        notebook = json.loads(text)
    except ValueError as exc:
        raise _Failure('notebook output is not JSON: %s :: case=%s' % (exc, case)) from None
    _check(notebook.get('nbformat') == 4 and isinstance(notebook.get('cells'), list),
           case, 'notebook structure wrong')
    _check(len(notebook['cells']) == len(cells), case, 'notebook cell count mismatch')
    for cell in notebook['cells']:
        _check(cell.get('cell_type') in ('markdown', 'code'), case, 'bad cell type')
        if cell.get('cell_type') == 'code':
            _check(cell.get('outputs') == [] and cell.get('execution_count') is None,
                   case, 'code cell fabricates outputs')
    return case


def _fuzz_docgen(rng, iteration):
    base = ('"""Module docs."""\nimport os\n\n'
            'def helper(a, b=2) -> int:\n    """Add things."""\n    return a + b\n')
    source = _mutate_text(rng, base) if rng.random() < 0.7 else repr(_mutate_obj(rng, {'x': 1}))
    try:
        rendered = docgen.build_doc_markdown(source, 'fuzzmod.py')
    except ValueError:
        return repr(source)[:200]
    _check(rendered.startswith('# fuzzmod.py'), source, 'docgen heading missing')
    return repr(source)[:200]


def _fuzz_mdhtml(rng, iteration):
    base = '# Head & <script>\n\nPara **bold** `code <x>` [link](https://e.example).\n\n- item\n'
    text = _mutate_text(rng, base)
    try:
        rendered = mdhtml.build_html(text, 'T & <x>')
    except ValueError:
        return repr(text)[:200]
    _check(rendered.startswith('<!DOCTYPE html>'), text, 'mdhtml doctype missing')
    _check('<script' not in rendered, text, 'mdhtml passed raw markup through')
    return repr(text)[:200]


def _fuzz_pnggen(rng, iteration):
    base = {'width': 16, 'height': 12, 'pattern': 'checker',
            'color': [255, 0, 0], 'color2': [0, 0, 255], 'cell': 4}
    spec = _mutate_obj(rng, base)
    case = repr(spec)[:300]
    try:
        data = pnggen.pattern_png(spec)
    except ValueError:
        return case
    _check(data.startswith(pnggen._SIGNATURE), case, 'png signature missing')
    _check(data.endswith(b'IEND\xaeB`\x82'), case, 'png IEND missing')
    return case


def _fuzz_wavgen(rng, iteration):
    base = [{'freq': 440, 'duration': 0.1}, {'rest': True, 'duration': 0.05},
            {'freq': 220, 'duration': 0.1, 'wave': 'square'}]
    notes = _mutate_obj(rng, base)
    case = repr(notes)[:300]
    try:
        data = wavgen.build_wav(notes)
    except ValueError:
        return case
    _check(data[:4] == b'RIFF' and data[8:12] == b'WAVE', case, 'wav header wrong')
    return case


def _fuzz_lintfix(rng, iteration):
    base = 'import os\nimport sys\nx = sys.argv\n\ntry:\n    risky()\nexcept:\n    pass\n'
    source = _mutate_text(rng, base)
    fixed, applied = code_lint.suggest_fixes(source)
    case = repr(source)[:300]
    if applied:
        try:
            _ast.parse(fixed)
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise _Failure('suggest_fixes produced unparseable source: %s :: case=%s' % (exc, case)) from None
    else:
        _check(fixed == source, case, 'no fixes applied but source changed')
    return case


def _fuzz_astdiff(rng, iteration):
    base_a = 'import os\n\ndef load():\n    return 1\n'
    base_b = 'import json\n\ndef load():\n    return 2\n\ndef extra():\n    pass\n'
    before = _mutate_text(rng, base_a)
    after = _mutate_text(rng, base_b)
    case = (before, after)
    try:
        summary = astdiff.summarize(before, after)
    except ValueError:
        return repr(case)[:300]
    _check(isinstance(summary, dict) and isinstance(summary.get('added_functions'), list),
           case, 'astdiff summary shape wrong')
    _check(isinstance(astdiff.format_summary(summary), list), case, 'astdiff format wrong')
    return repr(case)[:300]


def _fuzz_convert(rng, iteration):
    base = 'Hello <world>\nSecond line & more text for conversion.'
    text = _mutate_text(rng, base)
    target = rng.choice(_convert.FORMATS)
    if target in ('pptx', 'xlsx', 'png', 'wav', 'ipynb') and rng.random() < 0.5:
        text = json.dumps(_mutate_obj(rng, {'x': 1}))
    case = (target, text[:100])
    try:
        data, suffix = _convert.convert(text, target, title=_mutate_text(rng, 'T'))
    except ValueError:
        return repr(case)
    _check(isinstance(data, bytes) and suffix.startswith('.'), case, 'convert output shape wrong')
    _check('.' + target == suffix or suffix == '.html' or suffix == '.ipynb' or suffix == '.txt',
           case, 'convert suffix wrong for target')
    return repr(case)


def _fuzz_refactor(rng, iteration):
    base = ('def helper(a):\n    return a + 1\n\n'
            'def use():\n    return helper(2)\n')
    source = _mutate_text(rng, base)
    new_name = rng.choice(['assist', 'helper', 'class', 'x y', 'helper'])
    case = (new_name, source[:120])
    try:
        renamed = refactor.rename_top_level(source, 'helper', new_name)
    except ValueError:
        return repr(case)
    try:
        _ast.parse(renamed)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise _Failure('rename produced unparseable source: %s :: case=%.300r' % (exc, case)) from None
    return repr(case)


def _fuzz_depcheck(rng, iteration):
    base = 'requests>=2.0\nflask==2.0.1\nnumpy\n'
    text = _mutate_text(rng, base)
    installed = {'requests': '2.31.0', 'flask': '2.0.1', 'numpy': '1.26'}
    report = depcheck.check_requirements(text, installed)
    case = text[:200]
    _check(isinstance(report.get('summary'), dict), case, 'depcheck summary missing')
    _check(report['summary']['total'] == len(report['requirements']), case, 'depcheck totals wrong')
    return repr(case)


def _fuzz_buildgen(rng, iteration):
    kind = rng.choice(['pyproject', 'makefile'])
    if kind == 'pyproject':
        base = {'name': 'my-tool', 'version': '1.0.0', 'dependencies': ['requests>=2.0']}
    else:
        base = {'targets': [{'name': 'test', 'deps': [], 'recipe': ['python3 -m unittest']}]}
    spec = _mutate_obj(rng, base)
    case = (kind, repr(spec)[:200])
    try:
        rendered = buildgen.generate(spec, kind)
    except ValueError:
        return repr(case)
    if kind == 'pyproject':
        _check('[project]' in rendered, case, 'pyproject section missing')
    else:
        _check(rendered.startswith('.PHONY:'), case, 'makefile header missing')
    return repr(case)


def _fuzz_templates(rng, iteration):
    base = 'Hello {{user.name}}, count={{count}}. Raw: {{raw|html}}'
    template = _mutate_text(rng, base)
    values = _mutate_obj(rng, {'user': {'name': 'Ada'}, 'count': 3, 'raw': '<b>'})
    case = (template[:100], repr(values)[:100])
    try:
        rendered, _count = templates.render(template, values)
    except ValueError:
        return repr(case)
    _check(isinstance(rendered, str), case, 'template rendered non-string')
    return repr(case)


def _rand_payload(rng):
    base = {'seq': 1, 'note': 'ok', 'detail': {'x': [1, 2]}}
    payload = _mutate_obj(rng, base, depth=2)
    if not isinstance(payload, dict):
        payload = {'value': payload}
    return {str(key): value for key, value in payload.items()}


def _fuzz_audit(rng, iteration):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'trail.jsonl'
        trail = audit_trail.AuditTrail(path)
        appended = 0
        for _ in range(rng.randint(1, 5)):
            try:
                trail.append(_rand_payload(rng))
                appended += 1
            except ValueError:
                continue
        _check(trail.verify() is True, appended, 'fresh audit trail does not verify')
        _check(len(trail.records()) == appended, appended, 'records() count mismatch')
        if path.is_file() and rng.random() < 0.7:
            lines = path.read_text(encoding='utf8').splitlines()
            if lines:
                index = rng.randrange(len(lines))
                lines[index] = _mutate_text(rng, lines[index])
                raw = ('\n'.join(lines) + ('\n' if lines else '')).encode('utf-8', 'surrogatepass')
                path.write_bytes(raw)
                result = trail.verify()
                _check(isinstance(result, bool), lines, 'verify() did not return bool')
                # Model the file exactly as verify() reads it: mutations may
                # insert line breaks or unencodable surrogates, both of which
                # change what splitlines()/lossy decoding produce.
                parsed = []
                clean = True
                for line in raw.decode('utf-8', 'replace').splitlines():
                    if not line.strip():
                        continue
                    try:
                        parsed.append(json.loads(line))
                    except (ValueError, RecursionError):
                        clean = False
                        break
                expected = clean and audit_trail.verify_records(parsed)
                _check(result == expected, lines, 'verify() disagrees with records')
        if rng.random() < 0.25:
            deep = Path(temp) / 'deep.jsonl'
            deep.write_text('{"a":' * 3000 + '1' + '}' * 3000 + '\n', encoding='utf8')
            deep_trail = audit_trail.AuditTrail(deep)
            _check(deep_trail.verify() is False, 'deep', 'deep-nesting line did not fail verify')
            _check(deep_trail.records() == [], 'deep', 'deep-nesting line was not skipped by records()')
        return 'audit appended=%d' % appended


def _fuzz_quarantine(rng, iteration):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        lines = []
        for _ in range(rng.randint(0, 4)):
            if rng.random() < 0.7:
                entry = {'name': rng.choice(['a.bin', 'b.bin', '../x', '']),
                         'verdict': rng.choice(['clean', 'infected', None, 3])}
                lines.append(json.dumps(entry))
            else:
                lines.append(_mutate_text(rng, '{"name": "a.bin", "verdict": "clean"}'))
        (root / 'manifest.jsonl').write_bytes('\n'.join(lines).encode('utf-8', 'surrogatepass'))
        result = quarantine_download.list_quarantine(root)
        _check(isinstance(result, dict), lines, 'list_quarantine did not return a dict')
        _check(isinstance(result.get('files'), list), lines, 'files is not a list')
        _check(result.get('count') == len(result.get('files') or []), lines, 'count mismatch')
        return repr(lines)


_TARGETS = (
    ('openapi', _fuzz_openapi),
    ('charts', _fuzz_charts),
    ('docx', _fuzz_docx),
    ('pdf', _fuzz_pdf),
    ('audit', _fuzz_audit),
    ('quarantine', _fuzz_quarantine),
    ('xlsx', _fuzz_xlsx),
    ('epub', _fuzz_epub),
    ('msgpack', _fuzz_msgpack),
    ('pptx', _fuzz_pptx),
    ('odt', _fuzz_odt),
    ('notebook', _fuzz_notebook),
    ('docgen', _fuzz_docgen),
    ('mdhtml', _fuzz_mdhtml),
    ('pnggen', _fuzz_pnggen),
    ('wavgen', _fuzz_wavgen),
    ('lintfix', _fuzz_lintfix),
    ('astdiff', _fuzz_astdiff),
    ('convert', _fuzz_convert),
    ('refactor', _fuzz_refactor),
    ('depcheck', _fuzz_depcheck),
    ('buildgen', _fuzz_buildgen),
    ('templates', _fuzz_templates),
)


def run_fuzz(seed=DEFAULT_SEED, iterations=250):
    """Run every target ``iterations`` times under one seeded RNG."""
    rng = random.Random(seed)
    failures = []
    for name, target in _TARGETS:
        for iteration in range(iterations):
            try:
                target(rng, iteration)
            except _Failure as exc:
                failures.append(dict(target=name, iteration=iteration, error=str(exc)[:400]))
            except Exception as exc:  # any non-ValueError escape is a finding
                failures.append(dict(target=name, iteration=iteration,
                                     error='unexpected %s: %s' % (type(exc).__name__, exc)[:400]))
            if len(failures) >= 20:
                break
        if len(failures) >= 20:
            break
    return dict(seed=seed, iterations=iterations, targets=len(_TARGETS),
                failures=failures, ok=not failures)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--seed', type=int, default=DEFAULT_SEED)
    parser.add_argument('--iterations', type=int, default=250)
    args = parser.parse_args(argv)
    report = run_fuzz(seed=args.seed, iterations=max(1, min(args.iterations, 100000)))
    print(json.dumps(report, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
