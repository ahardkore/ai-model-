import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import windows_chat_jobs as jobs


@unittest.skipUnless(os.name == 'nt', 'requires Windows locking and job objects')
class ChatJobs(unittest.TestCase):
    def test_setup_lock_session_scope_completion_and_cancellation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            worker = tmp / 'worker.py'
            worker.write_text('''import json,sys,time\nfrom pathlib import Path\nfrom windows_job import wait_for_authorization\nwait_for_authorization()\np=Path(sys.argv[1])\n(p.parent/'progress.json').write_text(json.dumps({'phase':'downloading_model','completed':2,'total':10}))\nwhile not (p.parent/'finish').exists(): time.sleep(.05)\np.write_text(json.dumps({'message':'ready','model':sys.argv[3]}))\n''', encoding='utf8')
            # Spawned worker imports the repository module, not the temporary directory.
            with patch.object(jobs, 'WORKER', worker), patch.dict(os.environ, {'PYTHONPATH': str(Path(__file__).resolve().parent)}):
                manager = jobs.WindowsChatJobs(tmp / 'jobs', timeout=15)
                other = jobs.WindowsChatJobs(tmp / 'jobs', timeout=15)
                token = manager.start_chat_model('owner', tempfile.TemporaryDirectory(), tmp / 'data', 'compact')
                with self.assertRaisesRegex(ValueError, 'Unknown job'):
                    manager.get(token, 'different')
                with self.assertRaisesRegex(ValueError, 'already running'):
                    other.start_chat_model('owner', tempfile.TemporaryDirectory(), tmp / 'data', 'compact')
                for _ in range(100):
                    state = manager.get(token, 'owner')
                    if state.get('progress'):
                        break
                    time.sleep(.05)
                self.assertEqual(state['progress'], {'phase':'downloading_model','completed':2,'total':10})
                (manager.root / token / 'finish').touch()
                for _ in range(100):
                    state = manager.get(token, 'owner')
                    if state['state'] == 'done':
                        break
                    time.sleep(.05)
                self.assertEqual(state['model'], 'compact')
                token2 = other.start_chat_model('owner', tempfile.TemporaryDirectory(), tmp / 'data', 'standard')
                other.get(token2, 'owner', cancel=True)
                for _ in range(100):
                    state = other.get(token2, 'owner')
                    if state['state'] == 'done':
                        break
                    time.sleep(.05)
                self.assertIn('cancelled', state['error'])


if __name__ == '__main__':
    unittest.main()
