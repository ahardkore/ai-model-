import csv
import json
import tempfile
import unittest
from pathlib import Path

from evaluate_popqa100 import contains_alias, load, usable_answer
from train06 import normalize


class PopQAEvaluationTests(unittest.TestCase):
    def test_alias_match_uses_normalized_token_boundaries(self):
        self.assertTrue(contains_alias('A citation to Mount Everest.', ['mount everest']))
        self.assertFalse(contains_alias('Mount Everesting', ['mount everest']))

    def test_clarification_is_not_scored_by_incidental_alias(self):
        instruction = "Which city? Texas, Mexico; add a country or US state after a comma."
        self.assertTrue(contains_alias(instruction, ["US"]))
        self.assertFalse(usable_answer("Travel", instruction))
        self.assertFalse(usable_answer("Guide", "Try a supported knowledge topic."))
        self.assertTrue(usable_answer("Wikidata facts", "Texas · Q1439"))

    def test_training_duplicate_filter_is_exact_normalized_question_only(self):
        columns = ['question', 'possible_answers', 'prop']
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'popQA.tsv'
            with source.open('w', newline='', encoding='utf8') as stream:
                writer = csv.DictWriter(stream, fieldnames=columns, delimiter='\t')
                writer.writeheader()
                writer.writerow({'question': 'Who wrote Moby-Dick?', 'possible_answers': json.dumps(['Herman Melville']), 'prop': 'author'})
                writer.writerow({'question': 'Who was the author of Moby-Dick?', 'possible_answers': json.dumps(['Herman Melville']), 'prop': 'author'})
            rows, excluded, digest = load(source, {normalize('Who wrote Moby-Dick?')})
            self.assertEqual(excluded, 1)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['question'], 'Who was the author of Moby-Dick?')
            self.assertEqual(len(digest), 64)


if __name__ == '__main__':
    unittest.main()
