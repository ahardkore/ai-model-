"""Gated tier tranche 11: host/kernel/boot artifacts (#56/#59/#62/#63),
persistence artifacts (#73), credential vault (#100), mail (#93)."""
import hashlib
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

import audit_trail
import credentials
import hostmods
import mail_tools
import persistence
import rea_tools

PASSPHRASE = 'correct horse battery'


class HostmodTests(unittest.TestCase):
    def test_acknowledgment_gate(self):
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            hostmods.write_hostmod('/tmp/unused', 'sysctl', {'settings': {'a.b': 1}},
                                   acknowledged=False, installer_confirmed=True)

    def test_installer_gate_for_host_kinds(self):
        for kind, spec in (('sysctl', {'settings': {'a.b': 1}}),
                           ('bootloader', {'entries': [{'title': 'x', 'kernel': '/vmlinuz'}]}),
                           ('vm', {'name': 'vm1', 'vcpus': 1, 'memory_mb': 512, 'disk_gb': 1})):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, 'installer confirmation'):
                hostmods.write_hostmod('/tmp/unused', kind, spec,
                                       acknowledged=True, installer_confirmed=False)

    def test_kernel_module_is_code_generation_only(self):
        with TemporaryDirectory() as temp:
            record = hostmods.write_hostmod(Path(temp) / 'km', 'kernel_module',
                                            {'name': 'grove_led'},
                                            acknowledged=True, installer_confirmed=False)
        self.assertEqual(sorted(f['name'] for f in record['files']),
                         ['Makefile', 'dkms.conf', 'grove_led.c'])

    def test_generated_content(self):
        sysctl = hostmods.generate('sysctl', {'settings': {'vm.swappiness': 10}})
        self.assertIn('vm.swappiness = 10', sysctl['99-grove.conf'])
        self.assertIn('Rollback', sysctl['99-grove.conf'])
        unit = hostmods.generate('systemd', {'unit_name': 'grove-agent',
                                             'exec_start': '/usr/bin/agent'})
        self.assertIn('ExecStart=/usr/bin/agent', unit['grove-agent.service'])
        boot = hostmods.generate('bootloader', {'entries': [
            {'title': 'Linux', 'kernel': '/vmlinuz', 'cmdline': 'quiet'}]})
        self.assertIn("menuentry 'Linux'", boot['grove-bootloader.cfg'])
        vm = hostmods.generate('vm', {'name': 'build-1', 'vcpus': 2,
                                      'memory_mb': 4096, 'disk_gb': 40})
        ET.fromstring(vm['build-1.xml'].split('\n', 1)[1])

    def test_bad_specs_rejected(self):
        for kind, spec in (('sysctl', {'settings': {'bad key!': 1}}),
                           ('systemd', {'unit_name': 'x', 'exec_start': 'rm -rf /\nbad'}),
                           ('kernel_module', {'name': 'Bad-Name'}),
                           ('bootloader', {'entries': [{'title': 'x', 'kernel': 'relative'}]}),
                           ('vm', {'name': 'Bad', 'vcpus': 1, 'memory_mb': 512, 'disk_gb': 1}),
                           ('ninja', {})):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                hostmods.generate(kind, spec)

    def test_bundle_files_and_manifest(self):
        with TemporaryDirectory() as temp:
            dest = Path(temp) / 'boot'
            record = hostmods.write_hostmod(
                dest, 'bootloader',
                {'entries': [{'title': 'Linux', 'kernel': '/vmlinuz'}]},
                acknowledged=True, installer_confirmed=True)
            written = dest / 'grove-bootloader.cfg'
            self.assertTrue(written.is_file())
            self.assertEqual(stat.S_IMODE(written.stat().st_mode), 0o600)
            manifest = json.loads((dest / 'grove-hostmod.json').read_text(encoding='utf-8'))
            self.assertTrue(manifest['installer_class'])
            self.assertEqual(record['files'][0]['sha256'],
                             hashlib.sha256(written.read_bytes()).hexdigest())


class PersistenceTests(unittest.TestCase):
    def test_gates(self):
        spec = {'name': 'x', 'schedule': '* * * * *', 'command': 'true'}
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            persistence.write_persistence('/tmp/unused', 'cron', spec,
                                          acknowledged=False, installer_confirmed=True)
        with self.assertRaisesRegex(ValueError, 'installer confirmation'):
            persistence.write_persistence('/tmp/unused', 'cron', spec,
                                          acknowledged=True, installer_confirmed=False)

    def test_cron_artifact(self):
        files = persistence.generate('cron', {'name': 'grove-backup',
                                              'schedule': '15 3 * * *', 'user': 'root',
                                              'command': '/usr/local/bin/backup'})
        content = files['grove-backup.cron']
        self.assertIn('15 3 * * * root /usr/local/bin/backup', content)
        self.assertIn('Rollback', content)

    def test_systemd_pair_and_autostart(self):
        files = persistence.generate('systemd', {'name': 'grove-snap',
                                                 'command': '/usr/bin/snap',
                                                 'on_calendar': 'daily'})
        self.assertEqual(sorted(files), ['grove-snap.service', 'grove-snap.timer'])
        self.assertIn('OnCalendar=daily', files['grove-snap.timer'])
        desk = persistence.generate('autostart', {'name': 'tray', 'exec': '/usr/bin/tray'})
        self.assertIn('Type=Application', desk['tray.desktop'])

    def test_bad_schedule_rejected(self):
        with self.assertRaises(ValueError):
            persistence.generate('cron', {'name': 'x', 'schedule': 'every day',
                                          'command': 'true'})


class CredentialVaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.vault = Path(self.temp.name) / 'vault.enc'
        self.audit = Path(self.temp.name) / 'audit.jsonl'

    def tearDown(self):
        self.temp.cleanup()

    def test_round_trip_and_mode(self):
        credentials.set_credential(self.vault, 'smtp', 's3cr3t', PASSPHRASE,
                                   audit_path=self.audit)
        self.assertEqual(stat.S_IMODE(self.vault.stat().st_mode), 0o600)
        self.assertEqual(credentials.get_credential(self.vault, 'smtp', PASSPHRASE),
                         's3cr3t')

    def test_wrong_passphrase_and_tamper(self):
        credentials.set_credential(self.vault, 'smtp', 's3cr3t', PASSPHRASE)
        with self.assertRaisesRegex(ValueError, 'passphrase or corrupt'):
            credentials.get_credential(self.vault, 'smtp', 'wrong passphrase')
        blob = bytearray(self.vault.read_bytes())
        blob[-1] ^= 1
        self.vault.write_bytes(bytes(blob))
        with self.assertRaisesRegex(ValueError, 'passphrase or corrupt'):
            credentials.get_credential(self.vault, 'smtp', PASSPHRASE)

    def test_listing_never_exposes_values(self):
        credentials.set_credential(self.vault, 'smtp', 's3cr3t', PASSPHRASE)
        listing = credentials.list_credentials(self.vault, PASSPHRASE)
        self.assertEqual([row['name'] for row in listing], ['smtp'])
        self.assertNotIn('s3cr3t', json.dumps(listing))

    def test_expiry_and_rotation(self):
        credentials.set_credential(self.vault, 'temp', 'xyz', PASSPHRASE, ttl_days=0)
        with self.assertRaisesRegex(ValueError, 'expired'):
            credentials.get_credential(self.vault, 'temp', PASSPHRASE)
        credentials.set_credential(self.vault, 'main', 'value', PASSPHRASE)
        credentials.rotate_passphrase(self.vault, PASSPHRASE, 'new passphrase 99')
        with self.assertRaises(ValueError):
            credentials.get_credential(self.vault, 'main', PASSPHRASE)
        self.assertEqual(credentials.get_credential(self.vault, 'main', 'new passphrase 99'),
                         'value')

    def test_delete_and_audit_without_secrets(self):
        credentials.set_credential(self.vault, 'smtp', 's3cr3t', PASSPHRASE,
                                   audit_path=self.audit)
        credentials.get_credential(self.vault, 'smtp', PASSPHRASE, audit_path=self.audit)
        credentials.delete_credential(self.vault, 'smtp', PASSPHRASE, audit_path=self.audit)
        with self.assertRaises(ValueError):
            credentials.get_credential(self.vault, 'smtp', PASSPHRASE)
        trail = audit_trail.AuditTrail(self.audit)
        self.assertTrue(trail.verify())
        log_text = self.audit.read_text(encoding='utf-8')
        self.assertNotIn('s3cr3t', log_text)
        self.assertNotIn(PASSPHRASE, log_text)

    def test_validation(self):
        with self.assertRaises(ValueError):
            credentials.set_credential(self.vault, 'bad name!', 'v', PASSPHRASE)
        with self.assertRaises(ValueError):
            credentials.set_credential(self.vault, 'ok', 'v', 'short')
        with self.assertRaises(ValueError):
            credentials.set_credential(self.vault, 'ok', 'v' * 9000, PASSPHRASE)


class FakeSMTP:
    last = None

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.calls = host, port, []
        FakeSMTP.last = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        self.calls.append('ehlo')

    def starttls(self):
        self.calls.append('starttls')

    def login(self, username, password):
        self.calls.append(('login', username))

    def send_message(self, message):
        self.calls.append(('send', message['Subject']))
        return {}


class FakeIMAP:
    def __init__(self, host, port, timeout=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, username, password):
        pass

    def select(self, mailbox, readonly=False):
        return 'OK', [b'2']

    def search(self, charset, criterion):
        return 'OK', [b'1 2']

    def fetch(self, message_id, query):
        raw = (b'From: A <a@example.com>\r\nSubject: Hello\r\n'
               b'Date: Mon, 1 Jan 2024 00:00:00 +0000\r\n\r\n')
        return 'OK', [(b'%s (BODY[HEADER.FIELDS] {10}' % message_id, raw), b')']


class MailToolsTests(unittest.TestCase):
    def test_send_requires_tls_and_logs_in(self):
        with patch.object(mail_tools, 'resolve_public', return_value=['93.184.216.34']), \
                patch.object(mail_tools.smtplib, 'SMTP', FakeSMTP):
            result = mail_tools.send_mail(
                host='mail.example.com', username='u@example.com', password='pw',
                sender='u@example.com', recipients=['a@example.com'],
                subject='Hi', body='Body')
        self.assertEqual(result, {'sent': 1, 'refused': []})
        self.assertEqual(FakeSMTP.last.calls[1], 'starttls')
        self.assertEqual(FakeSMTP.last.calls[2], ('login', 'u@example.com'))

    def test_list_headers(self):
        with patch.object(mail_tools, 'resolve_public', return_value=['93.184.216.34']), \
                patch.object(mail_tools.imaplib, 'IMAP4_SSL', FakeIMAP):
            listing = mail_tools.list_mail_headers(
                host='mail.example.com', username='u@example.com', password='pw')
        self.assertEqual(listing['count'], 2)
        self.assertEqual(listing['messages'][0]['subject'], 'Hello')
        self.assertEqual(listing['messages'][0]['from'], 'A <a@example.com>')

    def test_validation(self):
        base = dict(host='mail.example.com', username='u', password='p',
                    sender='u@example.com', recipients=['a@example.com'],
                    subject='s', body='b')
        for override in ({'sender': 'nope'}, {'recipients': []},
                         {'recipients': ['bad']}, {'subject': 'two\nlines'},
                         {'port': 70000}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                with patch.object(mail_tools, 'resolve_public', return_value=['93.184.216.34']):
                    mail_tools.send_mail(**{**base, **override})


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
        return handle_coding(dict(session='gated2', action=action, **extra),
                             code_workspace=self.workspace, bot=self.bot, preview=False)

    def test_hostmod_and_persistence_require_acknowledgment(self):
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            self.call('hostModWrite', name='boot', kind='bootloader', text='{}')
        with self.assertRaisesRegex(ValueError, 'acknowledgment'):
            self.call('persistWrite', name='per', kind='cron', text='{}')

    def test_hostmod_installer_confirmation_flow(self):
        rea_tools.acknowledge(self.gate_root)
        spec = json.dumps({'settings': {'vm.swappiness': 10}})
        with self.assertRaisesRegex(ValueError, 'installer confirmation'):
            self.call('hostModWrite', name='tuning', kind='sysctl', text=spec)
        record = self.call('hostModWrite', name='tuning', kind='sysctl', text=spec,
                           installer_confirmed=True)
        self.assertEqual(record['path'], 'artifacts/tuning/')
        self.assertTrue((self.root / 'artifacts' / 'tuning' / '99-grove.conf').is_file())

    def test_credential_lifecycle_via_dashboard(self):
        rea_tools.acknowledge(self.gate_root)
        self.call('credential', operation='set', credential_name='smtp',
                  secret='s3cr3t', passphrase=PASSPHRASE)
        got = self.call('credential', operation='get', credential_name='smtp',
                        passphrase=PASSPHRASE)
        self.assertEqual(got['value'], 's3cr3t')
        listing = self.call('credential', operation='list', passphrase=PASSPHRASE)
        self.assertEqual([row['name'] for row in listing['credentials']], ['smtp'])
        self.call('credential', operation='delete', credential_name='smtp',
                  passphrase=PASSPHRASE)
        listing = self.call('credential', operation='list', passphrase=PASSPHRASE)
        self.assertEqual(listing['credentials'], [])

    def test_mail_send_uses_vault_credential(self):
        rea_tools.acknowledge(self.gate_root)
        credentials.set_credential(self.gate_root / 'credential-vault.enc',
                                   'smtp', 'vault-pw', PASSPHRASE)
        with patch.object(mail_tools, 'resolve_public', return_value=['93.184.216.34']), \
                patch.object(mail_tools.smtplib, 'SMTP', FakeSMTP):
            result = self.call('mail', operation='send', host='mail.example.com',
                               username='u@example.com', credential_name='smtp',
                               passphrase=PASSPHRASE, sender='u@example.com',
                               recipients=json.dumps(['a@example.com']),
                               subject='Hi', text='Body')
        self.assertEqual(result['sent'], 1)


if __name__ == '__main__':
    unittest.main()
