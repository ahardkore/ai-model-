"""Bounded history reads, cursor validation and session isolation."""
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from memory import history, history_page
from request_validation import validate_request, RequestValidationError

class HistoryPages(unittest.TestCase):
    def test_keyset_pages_keep_all_turns_and_sessions_separate(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / 'history.db'
            for i in range(15):
                history(db, 'owner', append=(str(i), 'answer'))
                history(db, 'other', append=('private', 'secret'))
            page = history_page(db, 'owner')
            self.assertEqual([q for q,a in page['turns']], list(map(str, range(9,15))))
            all_turns = page['turns']
            while page['has_more']:
                page = history_page(db, 'owner', page['before'])
                self.assertLessEqual(len(page['turns']), 6)
                all_turns = page['turns'] + all_turns
            self.assertEqual([q for q,a in all_turns], list(map(str, range(15))))
            self.assertEqual(history_page(db, 'empty')['turns'], [])

    def test_invalid_cursor_is_rejected_before_dispatch(self):
        for cursor in (True, 0, -1, '7', 2**63, None):
            with self.subTest(cursor=cursor), self.assertRaises(RequestValidationError):
                validate_request(dict(action='historyPage', session='owner', before=cursor))
