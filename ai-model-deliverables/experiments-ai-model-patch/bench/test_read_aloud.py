import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

import read_aloud as ra


def make_library(root, books):
    """books: list of (id, title, text). Writes books/catalog.json and one .txt per book."""
    (root / 'books').mkdir(parents=True, exist_ok=True)
    catalog = []
    for book_id, title, text in books:
        (root / 'books' / f'{book_id}.txt').write_text(text, encoding='utf8')
        catalog.append(dict(id=book_id, title=title, author='', subject='fiction', license='PD',
                            characters=len(text), shard=f'books/{book_id}.txt'))
    (root / 'books' / 'catalog.json').write_text(json.dumps(catalog), encoding='utf8')


SENTENCE = 'It was a long road and a warm day. '
LONG = ''.join(f'{SENTENCE}Sentence number {i} is here. ' for i in range(900))


class ParseTests(unittest.TestCase):
    def test_read_requests(self):
        self.assertEqual(ra.parse('read Huckleberry Finn to me'), ('read', 'Huckleberry Finn'))
        self.assertEqual(ra.parse('Read Huckleberry Finn.'), ('read', 'Huckleberry Finn'))
        self.assertEqual(ra.parse('could you read me Dracula please'), ('read', 'Dracula'))
        self.assertEqual(ra.parse('read the book Emma aloud'), ('read', 'the book Emma'))

    def test_controls(self):
        self.assertEqual(ra.parse('pause'), ('pause',))
        self.assertEqual(ra.parse('Resume reading'), ('resume',))
        self.assertEqual(ra.parse('continue'), ('resume',))
        self.assertEqual(ra.parse('stop reading.'), ('stop',))
        self.assertEqual(ra.parse('bookmark this'), ('bookmark',))
        self.assertEqual(ra.parse('mark my place'), ('bookmark',))

    def test_ordinary_chat_is_not_taken(self):
        self.assertIsNone(ra.parse('what is the capital of France'))
        self.assertIsNone(ra.parse('stop the car'))
        self.assertIsNone(ra.parse('pause for thought, then answer'))
        self.assertIsNone(ra.parse(''))


class FindTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        make_library(self.root, [
            ('adventures-of-huckleberry-finn', 'Adventures of Huckleberry Finn', 'Huck text.'),
            ('the-adventures-of-tom-sawyer', 'The Adventures of Tom Sawyer', 'Tom text.'),
            ('emma', 'Emma', 'Emma text.'),
        ])

    def tearDown(self):
        self.dir.cleanup()

    def test_matches_by_words(self):
        self.assertEqual(ra.find_book(self.root, 'Huckleberry Finn')['id'], 'adventures-of-huckleberry-finn')
        self.assertEqual(ra.find_book(self.root, 'huckleberry')['id'], 'adventures-of-huckleberry-finn')
        self.assertEqual(ra.find_book(self.root, 'Tom Sawyer')['id'], 'the-adventures-of-tom-sawyer')

    def test_no_match(self):
        self.assertIsNone(ra.find_book(self.root, 'the weather report'))
        self.assertIsNone(ra.find_book(self.root, 'the news'))

    def test_unknown_read_falls_through_to_chat(self):
        self.assertIsNone(ra.handle(str(self.root / 'a.db'), 's1', 'read the news', str(self.root)))


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        make_library(self.root, [('long', 'The Long Road', LONG), ('short', 'Short Tale', 'Once upon a time. The end.')])
        self.db = str(self.root / 'assistant.db')
        self.spoken = []
        self.gate = threading.Event()
        self.gate.set()

    def tearDown(self):
        # stop and join every reading thread before the folder is removed
        for state in list(ra._threads.values()):
            state.stop_flag.set()
            state.resume_flag.set()
            if state.thread:
                state.thread.join(timeout=5)
        ra._threads.clear()
        self.dir.cleanup()

    def speaker(self, chunk):
        self.gate.wait()
        self.spoken.append(chunk)
        time.sleep(0.02)

    def test_read_whole_book_then_finished(self):
        reply = ra.handle(self.db, 'chat1', 'read Short Tale to me', str(self.root), speaker=self.speaker)
        self.assertIn('Reading Short Tale aloud', reply)
        self.assertTrue(ra.wait('chat1'))
        self.assertEqual(''.join(self.spoken), 'Once upon a time. The end.')
        self.assertEqual(ra.get_state(self.db, 'chat1')['status'], 'finished')

    def test_pause_resume_and_stop_keep_place(self):
        ra.handle(self.db, 'chat1', 'read The Long Road', str(self.root), speaker=self.speaker)
        time.sleep(0.2)
        self.assertIn('Paused', ra.handle(self.db, 'chat1', 'pause', str(self.root)))
        self.assertIn('already paused', ra.handle(self.db, 'chat1', 'pause', str(self.root)))
        paused_at = len(self.spoken)
        time.sleep(0.2)
        self.assertLessEqual(len(self.spoken), paused_at + 1)  # at most the passage in progress
        self.assertEqual(ra.get_state(self.db, 'chat1')['status'], 'paused')
        self.assertIn('Resuming', ra.handle(self.db, 'chat1', 'resume', str(self.root)))
        time.sleep(0.1)
        self.assertIn('Stopped', ra.handle(self.db, 'chat1', 'stop', str(self.root)))
        state = ra.get_state(self.db, 'chat1')
        self.assertEqual(state['status'], 'stopped')
        self.assertGreater(state['position'], 0)
        spoken_before_restart = len(self.spoken)

        # resume after a stop starts from the saved place, not from the beginning
        reply = ra.handle(self.db, 'chat1', 'resume', str(self.root), speaker=self.speaker)
        self.assertIn('Resuming The Long Road', reply)
        ra.wait('chat1', timeout=10)
        self.assertGreater(len(self.spoken), spoken_before_restart)
        # the text read after the resume is exactly the book from the saved place onward: nothing repeated or skipped
        self.assertEqual(''.join(self.spoken[spoken_before_restart:]), LONG[state['position']:])
        self.assertEqual(ra.get_state(self.db, 'chat1')['status'], 'finished')

    def test_bookmark_is_saved(self):
        ra.handle(self.db, 'chat1', 'read The Long Road', str(self.root), speaker=self.speaker)
        time.sleep(0.1)
        ra.handle(self.db, 'chat1', 'pause', str(self.root))
        reply = ra.handle(self.db, 'chat1', 'bookmark', str(self.root))
        self.assertIn('Saved your place in The Long Road', reply)
        self.assertIsNotNone(ra.get_state(self.db, 'chat1')['bookmark'])
        ra.handle(self.db, 'chat1', 'stop', str(self.root))

    def test_chats_are_separate(self):
        ra.handle(self.db, 'chatA', 'read The Long Road', str(self.root), speaker=self.speaker)
        time.sleep(0.1)
        ra.handle(self.db, 'chatA', 'stop', str(self.root))
        self.assertIsNone(ra.get_state(self.db, 'chatB'))
        self.assertIn('nothing to resume', ra.handle(self.db, 'chatB', 'resume', str(self.root)).lower())
        self.assertEqual(ra.get_state(self.db, 'chatA')['status'], 'stopped')

    def test_speaker_error_is_reported_not_raised(self):
        def broken(chunk):
            raise RuntimeError('no audio device')
        ra.handle(self.db, 'chat1', 'read Short Tale', str(self.root), speaker=broken)
        ra.wait('chat1')
        state = ra.get_state(self.db, 'chat1')
        self.assertEqual(state['status'], 'error')

    def test_controls_with_nothing_open(self):
        self.assertEqual(ra.handle(self.db, 'fresh', 'pause', str(self.root)), 'Nothing is being read right now.')
        self.assertIn('Nothing is open', ra.handle(self.db, 'fresh', 'bookmark', str(self.root)))


if __name__ == '__main__':
    unittest.main()
