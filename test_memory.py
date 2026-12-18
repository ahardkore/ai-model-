import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from memory import history, messages


class Memory(unittest.TestCase):
    def test_sessions(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'chat.db'
            history(path, 'a', append=('one','two'))
            history(path, 'a', append=('three','four'))
            self.assertEqual(history(path, 'b'), [])
            recent = history(path, 'a')
            prompt = messages('five', 'style', recent, list)
            self.assertEqual([m['content'] for m in prompt], ['style','one','two','three','four','five'])
            self.assertEqual(len(messages('x'*790, '', recent, list)), 1)
            self.assertEqual(history(path, 'a', clear=True), [])
