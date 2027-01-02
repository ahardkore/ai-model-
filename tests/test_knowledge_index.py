"""Document index: unspaced scripts, unreadable files, and chunk boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

from knowledge import chunks, excerpts, rebuild, search


class CjkSearch(unittest.TestCase):
    def index(self, text):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / 'policy.md').write_text(text, encoding='utf8')
        db = root / 'index.db'
        rebuild(root, db)
        return db

    def test_a_word_inside_a_chinese_sentence_is_found(self):
        db = self.index('本店退款政策：购买后七天内可申请退款。套餐说明见附录。\n')
        self.assertEqual(search(db, '退款')[0][0], 'policy.md')
        self.assertTrue(search(db, '政策'))
        self.assertTrue(search(db, '套餐说明'))

    def test_a_multi_character_phrase_matches_only_where_it_occurs(self):
        db = self.index('本店退款政策：购买后七天内可申请退款。\n')
        self.assertTrue(search(db, '申请退款', all_terms=True))
        self.assertEqual(search(db, '退款运费', all_terms=True), [])
        self.assertEqual(search(db, '完全无关'), [])

    def test_latin_search_is_unchanged_and_mixes_with_chinese(self):
        db = self.index('The fan is green. 风扇是绿色的。\n')
        self.assertEqual(search(db, 'green')[0][1], 'The fan is green. 风扇是绿色的。')
        self.assertTrue(search(db, 'fan 风扇', all_terms=True))

    def test_excerpts_answer_a_chinese_question_with_a_citation(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / 'policy.md').write_text('本店退款政策：购买后七天内可申请退款。\n', encoding='utf8')
        db = root / 'index.db'
        rebuild(root, db)
        result = excerpts(db, '如何申请退款？')
        self.assertIn('申请退款', result)
        self.assertIn('[policy.md]', result)

    def test_an_older_index_schema_is_rebuilt(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / 'a.md').write_text('old schema index\n', encoding='utf8')
        db = root / 'index.db'
        with sqlite3.connect(db) as old:
            old.execute('CREATE VIRTUAL TABLE docs USING fts5(source UNINDEXED, body)')
            old.execute("INSERT INTO docs VALUES ('stale.md','stale text')")
        self.assertEqual(rebuild(root, db), 1)
        self.assertEqual(search(db, 'stale'), [])
        self.assertEqual(search(db, 'schema')[0], ('a.md', 'old schema index'))


class UnreadableFiles(unittest.TestCase):
    def test_undecodable_file_is_skipped_and_reported(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / 'good.md').write_text('readable content\n', encoding='utf8')
        (root / 'bad.md').write_bytes(b'\xff\xfe\x00broken \x80\x81\n')
        (root / 'Z.txt').write_bytes(b'\x80\x80 second bad file')
        db = root / 'index.db'
        skipped = []
        self.assertEqual(rebuild(root, db, skipped=skipped), 1)
        self.assertEqual(sorted(skipped), ['Z.txt', 'bad.md'])
        self.assertEqual(search(db, 'readable')[0][0], 'good.md')

    def test_rebuild_without_a_skipped_list_still_succeeds(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / 'bad.md').write_bytes(b'\x80')
        (root / 'ok.txt').write_text('fine\n', encoding='utf8')
        self.assertEqual(rebuild(root, root / 'index.db'), 1)


class ChunkBoundaries(unittest.TestCase):
    def test_sentences_are_never_cut_mid_sentence_when_they_fit(self):
        sentences = [f'Sentence number {i} has the marker token.' for i in range(200)]
        text = ' '.join(sentences)
        pieces = chunks(text)
        self.assertTrue(all(len(piece) <= 800 for piece in pieces))
        for piece in pieces:
            self.assertTrue(piece.startswith('Sentence number '), piece[:40])
            self.assertTrue(piece.endswith('marker token.'), piece[-40:])
        self.assertEqual(sum(piece.count('marker token.') for piece in pieces), 200)

    def test_a_phrase_across_what_used_to_be_a_cut_is_found(self):
        filler = ' '.join(f'Filler sentence {i} is short.' for i in range(60))
        text = filler + ' The refund window is exactly fourteen days.'
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / 'long.md').write_text(text, encoding='utf8')
        db = root / 'index.db'
        rebuild(root, db)
        hits = search(db, 'refund window fourteen', all_terms=True)
        self.assertTrue(hits)
        self.assertIn('The refund window is exactly fourteen days.', hits[0][1])

    def test_over_long_words_and_unspaced_runs_are_cut_at_breaks_or_limit(self):
        for text in ('word ' * 500, '退款' * 500, 'x' * 2000):
            with self.subTest(text=text[:8]):
                pieces = chunks(text)
                self.assertTrue(all(0 < len(piece) <= 800 for piece in pieces))
                self.assertEqual(''.join(piece.replace(' ', '') for piece in pieces), text.replace(' ', ''))

    def test_long_space_separated_text_keeps_whole_words(self):
        pieces = chunks('word ' * 500)
        self.assertTrue(all(token == 'word' for piece in pieces for token in piece.split()))

    def test_paragraphs_stay_separate_chunks(self):
        self.assertEqual(chunks('one two.\n\nthree four.'), ['one two.', 'three four.'])


if __name__ == '__main__':
    unittest.main()
