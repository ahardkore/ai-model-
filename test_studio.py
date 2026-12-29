import importlib.util
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from assistant import Assistant
from studio import Studio


class StudioTest(unittest.TestCase):
    def test_documents(self):
        with TemporaryDirectory() as folder:
            cfg = dict(index=str(Path(folder)/'index.db'), models={}, profiles={})
            studio = Studio(folder, cfg)
            studio.action(dict(action='profile', name='Short', content='Brief'))
            studio.action(dict(action='index', name='guide.md', content='The battery lasts five hours.'))
            bot = Assistant(cfg, Path(folder)/'chat.db')
            route, reply = bot.ask('How long does the battery last?', 'a','Local tools','Short')
            self.assertEqual(route,'Documents')
            self.assertIn('five hours.', reply)
            self.assertIn('[guide.md]', reply)

    def test_versions(self):
        if importlib.util.find_spec('numpy') is None:
            self.skipTest('requires numpy')
        with TemporaryDirectory() as folder:
            cfg = dict(models={}, profiles={})
            studio = Studio(folder, cfg)
            for action in ('train','resume'):
                studio.action(dict(action=action, steps=4, content='banana', width=8, heads=2, context=5, layers=1, merges=0))
                self.assertEqual(studio.job.wait(timeout=15), 0)
                state = studio.status()
            self.assertEqual(state['losses'][-1][0], 8)
            self.assertEqual(len(state['versions']),2)
