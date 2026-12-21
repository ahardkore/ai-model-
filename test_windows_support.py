"""Safety checks for the incomplete Windows compatibility layer."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import studio
from windows_support import UnavailableJobs


class WindowsFallbacks(unittest.TestCase):
    def test_training_and_recovery_do_not_modify_pending_data_without_locks(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(studio, 'fcntl', None):
            root = Path(tmp)
            marker = root / 'Run-1.done'
            pending = root / 'Run-1.partial'
            marker.write_text('pending')
            pending.write_bytes(b'user data')
            instance = studio.Studio(root, {'profiles': {}, 'models': {}})
            instance.status()
            for action in ('train', 'stop', 'resume', 'index', 'unexpected'):
                with self.assertRaisesRegex(ValueError, 'not supported on Windows'):
                    instance.action({'action': action})
            self.assertEqual(marker.read_text(), 'pending')
            self.assertEqual(pending.read_bytes(), b'user data')
            self.assertFalse((root / 'Run-1.npz').exists())

    def test_jobs_fail_closed(self):
        jobs = UnavailableJobs(root='unused')
        for name in ('start', 'start_evaluation', 'start_index', 'start_chat_model', 'get'):
            with self.assertRaisesRegex(ValueError, 'not supported on Windows'):
                getattr(jobs, name)('unused')


if __name__ == '__main__':
    unittest.main()
