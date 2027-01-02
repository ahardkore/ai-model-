"""Quote integrity: verbatim matching, cuts, citations and keep-out phrases."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import icm_quotes


class QuoteIntegrity(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        for folder in ('sources/raw', '_meta', 'concepts', 'plans'):
            (self.root / folder).mkdir(parents=True, exist_ok=True)

    def note(self, rel, body, meta='---\ntype: concept\n---\n\n'):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(meta + body)
        return path

    def test_plain_source_quotes_must_appear_verbatim(self):
        (self.root / 'sources/raw/interview.txt').write_text('I budget with envelopes and cash.\n')
        self.note('concepts/envelopes.md', '# E\n\n## In their words\n\n'
                  '- "I budget with envelopes" (interview)\n')
        result = icm_quotes.check(self.root)
        self.assertTrue(result['ok'], result['problems'])
        self.assertEqual(result['quotes'], 1)
        self.note('concepts/envelopes.md', '# E\n\n## In their words\n\n'
                  '- "I budget with bank accounts" (interview)\n')
        result = icm_quotes.check(self.root)
        self.assertFalse(result['ok'])
        self.assertIn('not found in the source', result['problems'][0])

    def test_cut_pieces_must_appear_in_order_and_keep_their_negation(self):
        (self.root / 'sources/raw/talk.txt').write_text('[00:10] I budget with envelopes and never use credit cards.\n')
        self.note('concepts/c.md', '# C\n\n- "I budget with envelopes ... use credit cards" (talk 00:10)\n')
        result = icm_quotes.check(self.root)
        self.assertFalse(result['ok'])
        self.assertTrue(any('drops a negation' in problem for problem in result['problems']))
        self.note('concepts/c.md', '# C\n\n- "I budget with envelopes ... never use credit cards" (talk 00:10)\n')
        self.assertTrue(icm_quotes.check(self.root)['ok'])

    def test_timed_source_position_checks_neighbours_and_requires_a_stamp(self):
        (self.root / 'sources/raw/talk.txt').write_text(
            '[00:10] I budget with envelopes.\n[00:40] We tried an app once.\n')
        self.note('concepts/c.md', '# C\n\n- "I budget with envelopes" (talk 00:40)\n')
        result = icm_quotes.check(self.root)
        self.assertTrue(result['ok'])
        self.assertTrue(any('neighboring paragraph' in warning for warning in result['warnings']))
        self.note('concepts/c.md', '# C\n\n- "I budget with envelopes" (talk)\n')
        result = icm_quotes.check(self.root)
        self.assertFalse(result['ok'])
        self.assertIn('no timestamp', result['problems'][0])

    def test_paged_source_is_checked_by_page(self):
        (self.root / 'sources/raw/report.txt').write_text('Page 1\nfirst page text\nPage 2\nsecond page text\n')
        self.note('concepts/c.md', '# C\n\n- "first page text" (report page 2)\n')
        result = icm_quotes.check(self.root)
        self.assertFalse(result['ok'])
        self.assertIn('not found on the cited page', result['problems'][0])
        self.note('concepts/c.md', '# C\n\n- "first page text" (report page 1)\n')
        self.assertTrue(icm_quotes.check(self.root)['ok'])

    def test_unknown_key_and_missing_citation_are_reported(self):
        (self.root / 'sources/raw/interview.txt').write_text('text here.\n')
        self.note('concepts/c.md', '# C\n\n- "text here" (missing 00:10)\n')
        result = icm_quotes.check(self.root)
        self.assertTrue(any('unknown source key' in problem for problem in result['problems']))
        self.note('concepts/c.md', '# C\n\n## In their words\n\n- a line the speaker said\n')
        result = icm_quotes.check(self.root)
        self.assertTrue(any("'In their words' has no cited quote" in problem
                            for problem in result['problems']))

    def test_keep_out_phrases_fail_anywhere_outside_raw_and_meta(self):
        (self.root / 'sources/raw/interview.txt').write_text('Acme Corp said hello.\n')
        (self.root / '_meta/keep-out.txt').write_text('# names\nAcme Corp\n')
        self.assertTrue(icm_quotes.check(self.root)['ok'])
        self.note('plans/p.md', '# Plan\n\nAcme Corp says so.\n', meta='---\ntype: plan\n---\n\n')
        result = icm_quotes.check(self.root)
        self.assertFalse(result['ok'])
        self.assertTrue(any('keep-out' in problem for problem in result['problems']))

    def test_uncited_long_quotes_warn_and_aliases_work(self):
        (self.root / 'sources/raw/interview.txt').write_text('words that go on for a while here.\n')
        (self.root / '_meta/sources.txt').write_text('talk = interview.txt\n')
        self.note('concepts/c.md', '# C\n\n- "words that go on for a while here" (talk)\n')
        result = icm_quotes.check(self.root)
        self.assertTrue(result['ok'])
        self.assertEqual(result['quotes'], 1)
        self.note('plans/p.md', '# P\n\nShe said "this sentence has clearly more than eight words in it".\n',
                  meta='---\ntype: plan\n---\n\n')
        self.assertTrue(any('no citation' in warning for warning in icm_quotes.check(self.root)['warnings']))

    def test_missing_workspace_and_empty_bundle_are_honest(self):
        missing = icm_quotes.check(self.root / 'nope')
        self.assertFalse(missing['ok'])
        empty = icm_quotes.check(self.root)
        self.assertTrue(empty['ok'])
        self.assertTrue(any('No sources' in warning for warning in empty['warnings']))


if __name__ == '__main__':
    unittest.main()
