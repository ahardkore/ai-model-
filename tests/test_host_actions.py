"""Owner host actions: fixed argv only, no shell, dirty-tree refusal."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import host_actions


class FakeRun:
    """Records argv lists; replies from a script keyed by argv prefix."""
    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def __call__(self, argv, timeout=120, cwd=None):
        self.calls.append(list(argv))
        for prefix, reply in self.replies.items():
            if tuple(argv[:len(prefix)]) == prefix:
                return reply
        return (0, '', '')


class HostActionTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.home = self.root / 'home'
        (self.home / '.config' / 'systemd' / 'user').mkdir(parents=True)

    def user_unit(self):
        (self.home / '.config' / 'systemd' / 'user' / 'grove.service').write_text('[Unit]\n')

    def test_status_reads_memory_disk_and_service(self):
        self.user_unit()
        meminfo = self.root / 'meminfo'
        meminfo.write_text('MemTotal:       4096000 kB\nMemAvailable:   1024000 kB\n')
        self.assertEqual(host_actions._memory(str(meminfo)),
                         {'total_mib': 4000, 'available_mib': 1000})
        run = FakeRun({('systemctl', '--user', 'is-active'): (0, 'active\n', '')})
        info = host_actions.status(self.root, run=run, home=self.home)
        self.assertEqual(info['service_mode'], 'user')
        self.assertEqual(info['service_state'], 'active')
        self.assertEqual(run.calls[0], ['systemctl', '--user', 'is-active', 'grove.service'])
        self.assertIsNotNone(info['disk'])

    def test_status_without_unit_reports_none_mode(self):
        info = host_actions.status(self.root, run=FakeRun({}), home=self.home)
        self.assertIsNone(info['service_mode'])
        self.assertIsNone(info['service_state'])

    def test_restart_uses_fixed_argv(self):
        self.user_unit()
        run = FakeRun({('systemctl', '--user', 'restart'): (0, '', '')})
        result = host_actions.restart(self.root, run=run, home=self.home)
        self.assertTrue(result['ok'])
        self.assertEqual(run.calls, [['systemctl', '--user', 'restart', 'grove.service']])

    def test_restart_without_unit_refuses(self):
        with self.assertRaisesRegex(ValueError, 'install.sh --service'):
            host_actions.restart(self.root, run=FakeRun({}), home=self.home)

    def test_update_refuses_dirty_tree_and_never_pulls(self):
        self.user_unit()
        run = FakeRun({('git', '-C'): (0, ' M dirty.py\n', '')})
        with self.assertRaisesRegex(ValueError, 'uncommitted'):
            host_actions.update(self.root, run=run, home=self.home)
        flat = [a for call in run.calls for a in call]
        self.assertNotIn('pull', flat)

    def test_update_pulls_ff_only_then_restarts(self):
        self.user_unit()
        run = FakeRun({
            ('git', '-C'): (0, '', ''),
            ('systemctl', '--user', 'restart'): (0, '', ''),
        })
        result = host_actions.update(self.root, run=run, home=self.home)
        self.assertTrue(result['ok'])
        self.assertTrue(result['restart']['ok'])
        self.assertIn(['git', '-C', str(self.root), 'pull', '--ff-only'], run.calls)
        self.assertIn(['systemctl', '--user', 'restart', 'grove.service'], run.calls)

    def test_update_pull_failure_raises(self):
        self.user_unit()
        run = FakeRun({('git', '-C'): (0, '', '')})
        # second git call (pull) must fail: script by exact argv tail
        def flaky(argv, timeout=120, cwd=None):
            if argv[-1] == '--ff-only':
                return (1, '', 'diverged')
            return (0, '', '')
        with self.assertRaisesRegex(ValueError, 'pull --ff-only failed'):
            host_actions.update(self.root, run=flaky, home=self.home)

    def test_unknown_action_refused(self):
        with self.assertRaisesRegex(ValueError, 'status, restart or update'):
            host_actions.run_host_action('rm -rf /', self.root, run=FakeRun({}), home=self.home)


if __name__ == '__main__':
    unittest.main()
