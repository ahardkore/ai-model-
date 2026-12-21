import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import library_search as ls  # noqa: E402


class PassageTests(unittest.TestCase):
    def test_blank_line_paragraphs(self):
        self.assertEqual(list(ls.passages('one two\nthree\n\nfour\n\n\nfive')), ['one two three', 'four', 'five'])

    def test_long_runs_cut_at_line_boundaries(self):
        verses = '\n'.join(f'Verse number {i} says something quite ordinary here.' for i in range(400))
        pieces = list(ls.passages(verses))
        self.assertGreater(len(pieces), 1)
        self.assertTrue(all(len(p) <= ls.MAX_PASSAGE for p in pieces))
        self.assertEqual(' '.join(pieces).split(), verses.split())   # nothing lost or reordered

    def test_tokens_drop_stopwords_and_single_letters(self):
        self.assertEqual(ls.tokens('How do I make a Pump?'), ['make', 'pump'])


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.texts = [
            'Gravity water supply: a tank set above the house delivers water by gravity alone.',
            'Splint a broken arm by padding the limb and binding the splint firmly.',
            'Bees swarm in spring; hive the swarm in a basket and keep it shaded.',
        ]
        self.metas = [dict(id='rural', title='Rural Hygiene', subject='homesteading', license='PD'),
                      dict(id='cobb', title="Cobb's Anatomy", subject='medical', license='PD'),
                      dict(id='roman', title='Roman Farm', subject='homesteading', license='PD')]
        self.library = ls.Library(self.texts, self.metas)

    def test_ranks_the_matching_passage_first_with_citation(self):
        hits = self.library.search('gravity water tank', k=2)
        self.assertEqual(hits[0]['title'], 'Rural Hygiene')
        self.assertEqual(hits[0]['subject'], 'homesteading')
        self.assertIn('gravity', hits[0]['text'])

    def test_subject_filter(self):
        hits = self.library.search('broken arm splint', subject='homesteading')
        self.assertTrue(all(h['subject'] == 'homesteading' for h in hits))
        self.assertEqual(self.library.search('broken arm splint', subject='medical')[0]['title'], "Cobb's Anatomy")

    def test_no_match_and_empty_query(self):
        self.assertEqual(self.library.search('zzzz qqqq'), [])
        self.assertEqual(self.library.search('the of and'), [])

    def test_directory_loading_uses_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'train').mkdir()
            (root / 'train' / 'rural.txt').write_text(self.texts[0] + '\n\n' + self.texts[2] + '\n', encoding='utf8')
            manifest = dict(sources=[dict(id='rural', title='Rural Hygiene', subject='homesteading', license='PD',
                                          shard='train/rural.txt')])
            (root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf8')
            library = ls.Library.from_directory(root)
            self.assertEqual(len(library.texts), 2)
            self.assertEqual(library.search('bees swarm hive')[0]['title'], 'Rural Hygiene')


if __name__ == '__main__':
    unittest.main()
