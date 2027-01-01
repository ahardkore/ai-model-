"""mDNS announcement tests. avahi-publish is faked; nothing is published."""
import os
import subprocess
import unittest
from unittest.mock import Mock, patch

import discovery


class FakeProcess:
    def __init__(self):
        self.terminated = False
        self.killed = False
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def kill(self):
        self.killed = True
        self.returncode = -9

    def wait(self, timeout=None):
        if self.returncode is None:
            raise subprocess.TimeoutExpired('avahi-publish', timeout)
        return self.returncode


class AnnounceTests(unittest.TestCase):
    def test_announce_builds_avahi_argv_without_secrets(self):
        fake = FakeProcess()
        with patch.object(discovery.shutil, 'which', return_value='/usr/bin/avahi-publish'), \
             patch.object(discovery.subprocess, 'Popen', return_value=fake) as popen, \
             patch.object(discovery.socket, 'gethostname', return_value='pi5-lab'):
            handle = discovery.announce('coordinator', 8080)
        self.assertIsNotNone(handle)
        argv = popen.call_args.args[0]
        self.assertEqual(argv[0], '/usr/bin/avahi-publish')
        self.assertIn(discovery.SERVICE_TYPE, argv)
        self.assertIn('8080', argv)
        self.assertIn('role=coordinator', argv)
        self.assertTrue(any(item.startswith('version=') for item in argv))
        self.assertTrue(any('pi5-lab' in item for item in argv))
        self.assertFalse(any('token' in item.lower() for item in argv))
        handle.stop()
        self.assertTrue(fake.terminated)
        handle.stop()  # idempotent

    def test_missing_binary_disables_silently(self):
        with patch.object(discovery.shutil, 'which', return_value=None), \
             patch.object(discovery.subprocess, 'Popen') as popen:
            self.assertIsNone(discovery.announce('worker', 8091))
        popen.assert_not_called()

    def test_kill_switch_and_bad_ports(self):
        with patch.dict(os.environ, {'GROVE_MDNS': 'off'}), \
             patch.object(discovery.shutil, 'which', return_value='/usr/bin/avahi-publish'), \
             patch.object(discovery.subprocess, 'Popen') as popen:
            self.assertIsNone(discovery.announce('worker', 8091))
        popen.assert_not_called()
        for port in (0, 65536, '8080', None):
            with patch.object(discovery.shutil, 'which', return_value='/usr/bin/avahi-publish'):
                self.assertIsNone(discovery.announce('worker', port))

    def test_spawn_failure_is_silent(self):
        with patch.object(discovery.shutil, 'which', return_value='/usr/bin/avahi-publish'), \
             patch.object(discovery.subprocess, 'Popen', side_effect=OSError('no avahi')):
            self.assertIsNone(discovery.announce('worker', 8091))


class PolicyTests(unittest.TestCase):
    def test_loopback_binds_do_not_announce_by_default(self):
        for bind in ('127.0.0.1', 'localhost', '::1', ''):
            self.assertFalse(discovery.should_announce(bind))

    def test_lan_binds_announce_and_preview_never(self):
        self.assertTrue(discovery.should_announce('0.0.0.0'))
        self.assertTrue(discovery.should_announce('192.168.1.50'))
        self.assertFalse(discovery.should_announce('0.0.0.0', preview=True))

    def test_env_overrides(self):
        with patch.dict(os.environ, {'GROVE_MDNS': 'on'}):
            self.assertTrue(discovery.should_announce('127.0.0.1'))
            self.assertFalse(discovery.should_announce('127.0.0.1', preview=True))
        with patch.dict(os.environ, {'GROVE_MDNS': 'off'}):
            self.assertFalse(discovery.should_announce('0.0.0.0'))

    def test_service_name_is_sanitized(self):
        name = discovery.service_name('worker', hostname='my pi/../evil\nname')
        self.assertTrue(name.startswith('Grove worker'))
        self.assertNotIn('/', name)
        self.assertNotIn('\n', name)


if __name__ == '__main__':
    unittest.main()
