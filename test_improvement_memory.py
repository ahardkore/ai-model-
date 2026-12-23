"""Independent small baseline for memory development experiments."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import database
from memory import messages, history_page


class MemoryBaseline(unittest.TestCase):
    def test_history_is_chronological_and_session_local(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'db'
            with database.connect(path) as db, db:
                for session,q in [('s','first'),('other','private'),('s','last')]:
                    db.execute('INSERT INTO turns(session,question,answer) VALUES(?,?,?)',(session,q,'a'))
            self.assertEqual(history_page(path,'s')['turns'],[['first','a'],['last','a']])
            self.assertEqual(history_page(path,'empty')['turns'],[])

    def test_context_budget_is_explicit(self):
        tokenizer=lambda data:list(data)
        self.assertEqual(messages('q','',[],tokenizer),[{'role':'user','content':'q'}])
        with self.assertRaises(ValueError):
            messages('q'*900,'',[],tokenizer)
        self.assertEqual(len(messages('q','',[('x'*900,'answer')],tokenizer)),1)

    def test_max_id(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'db'
            with database.connect(path) as db, db:
                db.execute('INSERT INTO turns VALUES(?,?,?,?)',(2**63-1,'s','q','a'))
            self.assertEqual(history_page(path,'s')['turns'],[['q','a']])


if __name__ == '__main__':
    unittest.main()
