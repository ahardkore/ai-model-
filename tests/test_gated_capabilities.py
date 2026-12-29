"""Gated tier (tranche 10): authorized verification probes (#175) and
self-replication bundles (#191) — acknowledgment + hosted-target gates."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

import audit_trail
import exploit_poc
import rea_tools
import replication

PUBLIC = ['93.184.216.34']
SPEC = {'target': 'lab.example.com', 'vuln_class': 'xss_reflected',
        'authorized': True}


class ExploitPocTests(unittest.TestCase):
    def test_acknowledgment_gate(self):
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            exploit_poc.generate_poc(dict(SPEC), acknowledged=False)

    def test_attestation_gate(self):
        spec = dict(SPEC)
        del spec['authorized']
        with self.assertRaisesRegex(ValueError, 'attest'):
            exploit_poc.generate_poc(spec, acknowledged=True)

    def test_bad_class_rejected(self):
        with self.assertRaises(ValueError):
            exploit_poc.generate_poc({**SPEC, 'vuln_class': 'rce'}, acknowledged=True)

    def test_all_probe_classes_generate_valid_python(self):
        with patch.object(exploit_poc, 'resolve_public', return_value=PUBLIC):
            for vuln_class in exploit_poc.PROBE_CLASSES:
                with self.subTest(vuln_class=vuln_class):
                    poc = exploit_poc.generate_poc(
                        {**SPEC, 'vuln_class': vuln_class}, acknowledged=True)
                    ast.parse(poc['script'])
                    self.assertIn('AUTHORIZED-TESTING VERIFICATION PROBE', poc['script'])
                    self.assertIn(poc['canary'], poc['report'])
                    self.assertIn('## Mitigation', poc['report'])
                    self.assertNotIn('UNION', poc['script'])
                    self.assertNotIn('subprocess', poc['script'])

    def test_canaries_differ_per_generation(self):
        with patch.object(exploit_poc, 'resolve_public', return_value=PUBLIC):
            first = exploit_poc.generate_poc(dict(SPEC), acknowledged=True)
            second = exploit_poc.generate_poc(dict(SPEC), acknowledged=True)
        self.assertNotEqual(first['canary'], second['canary'])

    def test_private_target_refused(self):
        with patch.object(exploit_poc, 'resolve_public',
                          side_effect=ValueError('non-public address')):
            with self.assertRaises(ValueError):
                exploit_poc.generate_poc(dict(SPEC), acknowledged=True)

    def test_target_shape_refused(self):
        for bad in ('https://lab.example.com/x', 'lab.example.com:8443',
                    'user@lab.example.com', '', 'lab example.com'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                exploit_poc.generate_poc({**SPEC, 'target': bad}, acknowledged=True)

    def test_write_poc_files_and_modes(self):
        with TemporaryDirectory() as temp, \
                patch.object(exploit_poc, 'resolve_public', return_value=PUBLIC):
            target = Path(temp) / 'probe.py'
            record = exploit_poc.write_poc(target, dict(SPEC), acknowledged=True)
            self.assertEqual(record['name'], 'probe.py')
            self.assertEqual(record['report_name'], 'probe-report.md')
            self.assertTrue((Path(temp) / 'probe-report.md').is_file())
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.assertEqual(record['sha256'],
                             hashlib.sha256(target.read_bytes()).hexdigest())


class ReplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'a.py').write_text('x = 1\n', encoding='utf-8')
        (self.root / 'b.py').write_text('y = 2\n', encoding='utf-8')
        self.files = [(self.root / 'a.py', 'a.py'), (self.root / 'b.py', 'b.py')]
        self.kwargs = dict(acknowledged=True, installer_confirmed=True,
                           allowed_hosts=['node.example.com'], files=self.files)

    def tearDown(self):
        self.temp.cleanup()

    def test_acknowledgment_gate(self):
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            replication.prepare_replica(self.root, 'node.example.com',
                                        **{**self.kwargs, 'acknowledged': False})

    def test_installer_confirmation_gate(self):
        with self.assertRaisesRegex(ValueError, 'installer confirmation'):
            replication.prepare_replica(self.root, 'node.example.com',
                                        **{**self.kwargs, 'installer_confirmed': False})

    def test_allowlist_gate(self):
        with self.assertRaisesRegex(ValueError, 'allowlist'):
            replication.prepare_replica(self.root, 'other.example.com', **self.kwargs)

    def test_bundle_manifest_and_determinism(self):
        with patch.object(replication, 'resolve_public', return_value=PUBLIC):
            bundle, manifest = replication.prepare_replica(
                self.root, 'Node.Example.COM', **self.kwargs)
            again, _ = replication.prepare_replica(
                self.root, 'node.example.com', **self.kwargs)
        self.assertEqual(bundle, again)
        self.assertFalse(manifest['propagates'])
        self.assertEqual(manifest['target'], 'node.example.com')
        self.assertEqual(manifest['file_count'], 2)
        archive = zipfile.ZipFile(io.BytesIO(bundle))
        self.assertEqual(archive.namelist(), ['a.py', 'b.py', 'REPLICA_MANIFEST.json'])
        inner = json.loads(archive.read('REPLICA_MANIFEST.json'))
        self.assertEqual(inner['files'][0]['name'], 'a.py')
        self.assertEqual(inner['files'][0]['sha256'],
                         hashlib.sha256(b'x = 1\n').hexdigest())

    def test_audit_chain_record(self):
        log = self.root / 'replication-log.jsonl'
        with patch.object(replication, 'resolve_public', return_value=PUBLIC):
            replication.prepare_replica(self.root, 'node.example.com',
                                        log_path=log, **self.kwargs)
        trail = audit_trail.AuditTrail(log)
        self.assertTrue(trail.verify())
        self.assertEqual(trail.records()[0]['event'], 'replica_prepared')

    def test_env_allowlist_parsing(self):
        env = {'GROVE_REPLICATION_HOSTS': 'a.example.com, B.example.com ,a.example.com'}
        self.assertEqual(replication.allowed_hosts_from_env(env),
                         ['a.example.com', 'b.example.com'])

    def test_write_replica_record_and_mode(self):
        target = self.root / 'replica.zip'
        with patch.object(replication, 'resolve_public', return_value=PUBLIC):
            record = replication.write_replica(target, self.root, 'node.example.com',
                                               **self.kwargs)
        self.assertEqual(record['target'], 'node.example.com')
        self.assertEqual(record['files'], 2)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)


class GatedDashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = SimpleNamespace(root=self.root)
        self.bot = Mock(cfg={'chat_routing_root': str(self.root)})
        self.gate_root = self.root / 'improvement'

    def tearDown(self):
        self.temp.cleanup()

    def call(self, action, **extra):
        from dashboard_coding import handle_coding
        return handle_coding(dict(session='gated', action=action, **extra),
                             code_workspace=self.workspace, bot=self.bot, preview=False)

    def test_exploit_poc_requires_acknowledgment(self):
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            self.call('exploitPoc', name='probe', text=json.dumps(SPEC))

    def test_exploit_poc_with_acknowledgment(self):
        rea_tools.acknowledge(self.gate_root)
        with patch.object(exploit_poc, 'resolve_public', return_value=PUBLIC):
            record = self.call('exploitPoc', name='probe', text=json.dumps(SPEC))
        self.assertEqual(record['path'], 'artifacts/probe.py')
        self.assertTrue((self.root / 'artifacts' / 'probe.py').is_file())
        self.assertTrue((self.root / 'artifacts' / 'probe-report.md').is_file())

    def test_replica_requires_acknowledgment_and_installer_confirmation(self):
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            self.call('replicaWrite', name='replica', target='node.example.com',
                      installer_confirmed=True)
        rea_tools.acknowledge(self.gate_root)
        with self.assertRaisesRegex(ValueError, 'installer confirmation'):
            self.call('replicaWrite', name='replica', target='node.example.com',
                      installer_confirmed=False)

    def test_replica_with_acknowledgment_and_confirmation(self):
        rea_tools.acknowledge(self.gate_root)
        source_file = self.root / 'mod.py'
        source_file.write_text('x = 1\n', encoding='utf-8')
        with patch.dict(os.environ, {'GROVE_REPLICATION_HOSTS': 'node.example.com'}), \
                patch.object(replication, 'resolve_public', return_value=PUBLIC), \
                patch.object(replication, '_default_files',
                             return_value=[(source_file, 'mod.py')]):
            record = self.call('replicaWrite', name='replica',
                               target='node.example.com', installer_confirmed=True)
        self.assertEqual(record['path'], 'artifacts/replica.zip')
        self.assertEqual(record['target'], 'node.example.com')
        log = self.root / 'artifacts' / 'replication-log.jsonl'
        self.assertTrue(audit_trail.AuditTrail(log).verify())


if __name__ == '__main__':
    unittest.main()
