import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import library_learn as ll  # noqa: E402
import library_search as ls  # noqa: E402


class LearnTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.library = Path(self.tmp.name) / 'lib'
        self.library.mkdir()
        (self.library / 'manifest.json').write_text(json.dumps({'sources': []}), encoding='utf8')
        self.src = Path(self.tmp.name) / 'notes.txt'

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text):
        self.src.write_text(text, encoding='utf8')
        return self.src

    def test_added_text_is_searchable_with_citation(self):
        ll.add(self.library, self.write('Collect rainwater from the roof into a clean barrel and let it settle.\n\n'
                                        'Cover the barrel so mosquitoes cannot lay eggs in it.\n'),
               'Rainwater notes', 'homesteading', 'my own notes')
        hits = ls.Library.from_directory(self.library).search('rainwater barrel', k=1)
        self.assertEqual(hits[0]['title'], 'Rainwater notes')
        self.assertEqual(hits[0]['subject'], 'homesteading')
        self.assertEqual(hits[0]['license'], 'my own notes')

    def test_list_shows_added_entries(self):
        ll.add(self.library, self.write('Some plain text about fences.'), 'Fences', 'homesteading', 'x')
        self.assertEqual([e['title'] for e in ll.load_manifest(self.library)['sources']], ['Fences'])

    def test_duplicate_text_is_rejected(self):
        src = self.write('The same passage about gardening in spring.')
        ll.add(self.library, src, 'Garden', 'homesteading', 'x')
        with self.assertRaises(SystemExit):
            ll.add(self.library, src, 'Garden again', 'homesteading', 'x')

    def test_unknown_subject_is_rejected(self):
        with self.assertRaises(SystemExit):
            ll.add(self.library, self.write('Text.'), 'T', 'cooking', 'x')


if __name__ == '__main__':
    unittest.main()
