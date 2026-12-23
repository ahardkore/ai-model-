"""Briefings distinguish evidence, attempts, and human approval."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from autonomy_briefing import briefing, search, scheduler_status


class Briefing(unittest.TestCase):
    def test_memory_search_progress_and_approval_are_bounded_summaries(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for index, state in enumerate(('tests_failed', 'awaiting_review')):
                folder = root/('2026-12-22-'+str(index))
                folder.mkdir()
                (folder/'report.json').write_text(json.dumps(dict(
                    day='2026-12-22', started='2026-12-22T0'+str(index)+':00:00Z',
                    state=state, owner_goal='goal-one', goal='Correct numeric ranges',
                    changed=['a.py'], baseline_seconds=2, candidate_total_seconds=3,
                    private_prompt='must not be exposed', deployment='requires human approval')))
            rows = search(root, 'NUMERIC awaiting_review')
            self.assertEqual(len(rows), 1)
            self.assertNotIn('private_prompt', rows[0])
            result = briefing(root, '2026-12-22')
            self.assertEqual(result['experiments'], 2)
            self.assertEqual(result['goals']['goal-one']['attempts'], 2)
            self.assertEqual(result['goals']['goal-one']['latest_state'], 'awaiting_review')
            self.assertEqual(result['recorded_test_seconds'], 10)
            self.assertEqual(len(result['pending_review']), 1)
            self.assertIn('do not establish goal completion', result['evidence_note'])
            self.assertEqual(scheduler_status(root)['state'], 'not_started')
            (root/'idle-scheduler.json').write_text('[]')
            self.assertEqual(scheduler_status(root)['state'], 'not_started')

    def test_invalid_queries_are_rejected(self):
        with self.assertRaises(ValueError):
            search('.', 'x'*201)
        with self.assertRaises(ValueError):
            search('.', limit=True)
