"""Foundation tranche 1: OpenAPI consumption (#87), provenance audit
chain (#131), PDF generation (#101)."""
import hashlib
import json
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import audit_trail
import openapi_tools
import pdfgen


SPEC = {
    'openapi': '3.0.3',
    'info': {'title': 'Items API', 'version': '1.2.0'},
    'servers': [{'url': 'https://api.example.com/v1'}],
    'paths': {
        '/items': {
            'get': {
                'operationId': 'listItems',
                'summary': 'List items',
                'parameters': [
                    {'name': 'limit', 'in': 'query', 'required': False,
                     'schema': {'type': 'integer'}},
                ],
                'responses': {'200': {'description': 'ok'}, '400': {'description': 'bad'}},
            },
            'post': {
                'operationId': 'listItems',
                'requestBody': {'content': {'application/json': {}}},
                'responses': {'201': {'description': 'created'}},
            },
        },
        '/items/{item_id}': {
            'delete': {
                'parameters': [
                    {'name': 'item_id', 'in': 'path', 'required': True,
                     'schema': {'type': 'string'}},
                ],
                'responses': {'204': {'description': 'gone'}},
            },
        },
    },
}


class OpenApiTests(unittest.TestCase):
    def test_extracts_bounded_catalog(self):
        catalog = openapi_tools.extract_operations(SPEC)
        self.assertEqual(catalog['title'], 'Items API')
        self.assertEqual(catalog['server_url'], 'https://api.example.com/v1')
        self.assertEqual(catalog['count'], 3)
        by_id = {op['operation_id']: op for op in catalog['operations']}
        self.assertIn('listItems', by_id)
        self.assertEqual(by_id['listItems']['method'], 'GET')
        self.assertEqual(by_id['listItems']['parameters'][0]['type'], 'integer')
        self.assertEqual(by_id['listItems']['responses'], ['200', '400'])
        self.assertEqual(catalog['duplicate_operation_ids'], 1)
        post = [op for op in catalog['operations'] if op['method'] == 'POST'][0]
        self.assertTrue(post['has_request_body'])
        generated = [op for op in catalog['operations'] if op['method'] == 'DELETE'][0]
        self.assertTrue(generated['operation_id'].startswith('delete_items'))

    def test_rejects_non_openapi3_and_missing_paths(self):
        with self.assertRaises(ValueError):
            openapi_tools.extract_operations({'swagger': '2.0', 'paths': {}})
        with self.assertRaises(ValueError):
            openapi_tools.extract_operations({'openapi': '3.0.0'})
        with self.assertRaises(ValueError):
            openapi_tools.extract_operations(['not', 'a', 'dict'])

    def test_operation_cap_truncates_honestly(self):
        paths = {f'/p{i}': {'get': {'responses': {'200': {}}}} for i in range(600)}
        catalog = openapi_tools.extract_operations({'openapi': '3.1.0', 'info': {}, 'paths': paths})
        self.assertEqual(catalog['count'], openapi_tools.MAX_OPERATIONS)
        self.assertTrue(catalog['truncated'])

    def test_load_spec_text_json(self):
        parsed = openapi_tools.load_spec_text(json.dumps(SPEC))
        self.assertEqual(parsed['info']['title'], 'Items API')
        with self.assertRaises(ValueError):
            openapi_tools.load_spec_text('this is neither json nor yaml: [')
        with self.assertRaises(ValueError):
            openapi_tools.load_spec_text('')


class AuditTrailTests(unittest.TestCase):
    def test_append_and_verify_chain(self):
        with TemporaryDirectory() as folder:
            trail = audit_trail.AuditTrail(Path(folder) / 'trail.jsonl')
            self.assertTrue(trail.verify())
            first = trail.append({'event': 'download', 'sha256': 'aa'})
            second = trail.append({'event': 'inspect', 'sha256': 'bb'})
            third = trail.append({'event': 'inspect', 'sha256': 'cc'})
            self.assertIsNone(first['prev'])
            self.assertEqual(second['prev'], first['digest'])
            self.assertEqual(third['prev'], second['digest'])
            self.assertTrue(trail.verify())
            self.assertEqual(len(trail.records()), 3)

    def test_tamper_and_deletion_break_verification(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'trail.jsonl'
            trail = audit_trail.AuditTrail(path)
            trail.append({'event': 'one'})
            trail.append({'event': 'two'})
            trail.append({'event': 'three'})
            lines = path.read_text().splitlines()
            tampered = json.loads(lines[1])
            tampered['event'] = 'forged'
            lines[1] = json.dumps(tampered)
            path.write_text('\n'.join(lines) + '\n')
            self.assertFalse(trail.verify())
            path.write_text('\n'.join([lines[0], lines[2]]) + '\n')
            self.assertFalse(trail.verify())

    def test_append_rejects_non_object(self):
        with TemporaryDirectory() as folder:
            trail = audit_trail.AuditTrail(Path(folder) / 't.jsonl')
            with self.assertRaises(ValueError):
                trail.append(['not', 'an', 'object'])


class PdfGenTests(unittest.TestCase):
    def test_structure_xref_and_escaping(self):
        data = pdfgen.build_pdf('Costs (est) \\ total')
        self.assertTrue(data.startswith(b'%PDF-1.4'))
        self.assertTrue(data.strip().endswith(b'%%EOF'))
        self.assertIn(b'Costs \\(est\\) \\\\ total', data)
        offsets = [int(m.group(1)) for m in re.finditer(rb'\n(\d{10}) 00000 n ', data)]
        self.assertGreaterEqual(len(offsets), 4)
        for offset in offsets:
            self.assertRegex(data[offset:offset + 16].decode('latin-1'), r'^\d+ 0 obj')

    def test_multipage_and_write_record(self):
        text = '\n'.join(f'line {i}' for i in range(200))
        data = pdfgen.build_pdf([text, 'second page text'], title='Report')
        self.assertEqual(data.count(b'/Type /Page /'), 4)
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'sub' / 'report.pdf'
            record = pdfgen.write_pdf(target, [text, 'second page text'], title='Report')
            self.assertEqual(record['size'], len(data))
            self.assertEqual(record['sha256'], hashlib.sha256(data).hexdigest())
            self.assertEqual(record['pages'], 4)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            pdfgen.build_pdf([])
        with self.assertRaises(ValueError):
            pdfgen.build_pdf([42])
        with self.assertRaises(ValueError):
            pdfgen.build_pdf('x' * (pdfgen.MAX_TEXT_CHARS + 1))


class DashboardFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.workspace = SimpleNamespace(root=Path(self.temp.name))
        self.bot = SimpleNamespace(cfg={})

    def tearDown(self):
        self.temp.cleanup()

    def test_openapi_catalog_action(self):
        from dashboard_coding import handle_coding
        catalog = handle_coding(
            {'session': 'ft-test', 'action': 'openapiCatalog', 'text': json.dumps(SPEC)},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertGreaterEqual(catalog['count'], 1)
        self.assertIn('listItems', [o['operation_id'] for o in catalog['operations']])

    def test_openapi_catalog_from_workspace_file(self):
        from dashboard_coding import handle_coding
        Path(self.temp.name, 'spec.json').write_text(json.dumps(SPEC))
        catalog = handle_coding(
            {'session': 'ft-test', 'action': 'openapiCatalog', 'path': 'spec.json'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        self.assertGreaterEqual(catalog['count'], 1)

    def test_pdf_write_action(self):
        from dashboard_coding import handle_coding
        record = handle_coding(
            {'session': 'ft-test', 'action': 'pdfWrite',
             'name': 'notes', 'text': 'Hello (dashboard)'},
            code_workspace=self.workspace, bot=self.bot, preview=False)
        landed = Path(self.temp.name) / 'artifacts' / 'notes.pdf'
        self.assertTrue(landed.read_bytes().startswith(b'%PDF-'))
        self.assertEqual(record['path'], 'artifacts/notes.pdf')
        self.assertEqual(stat.S_IMODE(landed.stat().st_mode), 0o600)


if __name__ == '__main__':
    unittest.main()
