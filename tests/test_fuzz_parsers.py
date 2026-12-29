"""Tranche 3: seeded fuzz invariants + regressions for bugs the fuzzer found (#28/#174)."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET
import zipfile

import audit_trail
import charts
import docxgen
import fuzz_parsers
import openapi_tools
import quarantine_download


class FuzzRunTests(unittest.TestCase):
    def test_seeded_run_is_clean(self):
        report = fuzz_parsers.run_fuzz(seed=99, iterations=30)
        self.assertTrue(report['ok'], report['failures'][:3])
        self.assertEqual(report['targets'], 18)


class FuzzerFoundRegressions(unittest.TestCase):
    def test_charts_and_docx_survive_noncharacters(self):
        # U+FFFE/U+FFFF are invalid XML 1.0 chars despite being >= 0x20.
        svg = charts.build_svg({'type': 'bar', 'title': 'a\uffffb\ufffe',
                                'labels': ['x\uffff'], 'values': [1]})
        ET.fromstring(svg)
        data = docxgen.build_docx('line\uffffone', 'T\ufffe')
        archive = zipfile.ZipFile(io.BytesIO(data))
        ET.fromstring(archive.read('word/document.xml'))

    def test_openapi_tolerates_junk_shaped_specs(self):
        spec = {'openapi': '3.0.3', 'info': {}, 'paths': {
            '/x': {'get': {'parameters': 3.14, 'responses': {'200': {}}}},
            7: {'get': {}}, '/y': 'not-a-dict',
            '/z': {'post': {'parameters': 'junk'}}}}
        catalog = openapi_tools.extract_operations(spec)
        self.assertEqual(catalog['count'], 2)  # /x get and /z post; junk entries skipped
        self.assertTrue(all(op['parameters'] == [] for op in catalog['operations']))

    def test_audit_append_rejects_mixed_key_types_as_value_error(self):
        with TemporaryDirectory() as temp:
            trail = audit_trail.AuditTrail(Path(temp) / 't.jsonl')
            with self.assertRaises(ValueError):
                trail.append({'nested': {True: 1, 'a': 2}})

    def test_audit_verify_survives_corrupt_bytes(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 't.jsonl'
            trail = audit_trail.AuditTrail(path)
            trail.append({'seq': 1})
            raw = path.read_bytes()
            path.write_bytes(raw + b'\xff\xfe garbage \xed\xa0\x80\n')
            self.assertFalse(trail.verify())  # corrupt line breaks the chain, never raises
            self.assertIsInstance(trail.records(), list)

    def test_quarantine_list_survives_invalid_utf8_manifest(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'manifest.jsonl').write_bytes(b'\xff\xfe{"name": "a.bin"}\n{"name": "b.bin"}\n')
            result = quarantine_download.list_quarantine(root)
            self.assertIsInstance(result, dict)
            self.assertIsInstance(result['files'], list)


if __name__ == '__main__':
    unittest.main()
