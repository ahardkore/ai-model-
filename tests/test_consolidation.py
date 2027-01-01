"""Consolidation + intrinsic goal queue tests. All signals are faked."""
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import consolidation
import intrinsic_goals
import self_state

NOW = 1800000000.0  # 2027-01-15


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content))


class ConsolidationDistills(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.base = self.root / 'improvement'

    def test_awaiting_review_becomes_thread_and_is_idempotent(self):
        _write(self.base / 'latest.json', dict(
            state='awaiting_review', changed=True, experiment_id='exp-42',
            goal='Speed up the parser', day='2027-01-15'))
        first = consolidation.consolidate(self.root, NOW)
        self.assertEqual(first['threads'], 1)
        second = consolidation.consolidate(self.root, NOW + 3600)
        self.assertEqual(second, dict(threads=0, dispositions=0, episodes=0))
        threads = self_state.load(self.root)['threads']
        self.assertEqual([t['key'] for t in threads], ['exp-exp-42'])

    def test_repeated_failures_become_disposition(self):
        rows = [dict(experiment_id='e%d' % i, state='failed', day='2027-01-15',
                     stop_reason='runner_timeout') for i in range(3)]
        with patch('consolidation._history', return_value=rows):
            summary = consolidation.consolidate(self.root, NOW)
        self.assertGreaterEqual(summary['dispositions'], 1)
        dispositions = self_state.load(self.root)['dispositions']
        self.assertTrue(any(d['key'] == 'failures:runner_timeout' and d['hits'] == 3
                            for d in dispositions))
        self.assertEqual(len(self_state.load(self.root)['episodes']), 3)

    def test_runner_missing_becomes_thread(self):
        _write(self.base / 'idle-scheduler.json', dict(state='needs_runner_setup', day='2027-01-15'))
        consolidation.consolidate(self.root, NOW)
        keys = [t['key'] for t in self_state.load(self.root)['threads']]
        self.assertIn('runner-setup', keys)


class IntrinsicGoals(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.base = self.root / 'improvement'
        self.base.mkdir(parents=True)

    def _payload(self, complete):
        return patch('grove_doctor.dashboard_summary',
                     return_value=dict(payload_complete=complete,
                                       payload_missing=[] if complete else ['lamq88.py']))

    def test_health_goal_generated_and_auto_resolved(self):
        with self._payload(False):
            new, _state = intrinsic_goals.refresh(self.root, NOW)
        self.assertEqual([g['key'] for g in new], ['health-payload'])
        with self._payload(True):
            intrinsic_goals.refresh(self.root, NOW + 60)
        goal = self_state.load(self.root)['goals'][0]
        self.assertEqual(goal['status'], 'done')

    def test_deferral_habituates_health_but_never_unfinished(self):
        _write(self.base / 'latest.json', dict(
            state='awaiting_review', changed=True, experiment_id='exp-7',
            goal='Improve things', day='2027-01-15'))
        with self._payload(False):
            intrinsic_goals.refresh(self.root, NOW)
        goals = {g['key']: g for g in self_state.load(self.root)['goals']}
        health = goals['health-payload']
        unfinished = goals['unfinished-exp-7']
        intrinsic_goals.disposition(self.root, health['id'], 'deferred')
        goal = [g for g in self_state.load(self.root)['goals'] if g['id'] == health['id']][0]
        self.assertEqual(goal['status'], 'deferred')
        intrinsic_goals.disposition(self.root, health['id'], 'deferred')
        goal = [g for g in self_state.load(self.root)['goals'] if g['id'] == health['id']][0]
        self.assertEqual(goal['status'], 'dropped',
                         'health goals are dropped after 2 deferrals, not nagged forever')
        for _ in range(6):
            intrinsic_goals.disposition(self.root, unfinished['id'], 'deferred')
        goal = [g for g in self_state.load(self.root)['goals'] if g['id'] == unfinished['id']][0]
        self.assertEqual(goal['status'], 'deferred',
                         'unfinished review threads are never auto-dropped')

    def test_habituation_stops_regeneration(self):
        for cycle in range(3):
            with self._payload(False):
                intrinsic_goals.refresh(self.root, NOW + cycle * 100)
            goal = self_state.load(self.root)['goals'][0]
            self.assertEqual(goal['status'], 'queued', 'cycle %d regenerates' % cycle)
            intrinsic_goals.disposition(self.root, goal['id'], 'dismissed')
            state = self_state.load(self.root)
            state['goals'][0]['closed_at'] = NOW - 8 * 24 * 3600  # older than reopen window
            self_state.save(self.root, state)
        with self._payload(False):
            intrinsic_goals.refresh(self.root, NOW + 1000)
        self.assertEqual(self_state.load(self.root)['goals'][0]['status'], 'dismissed',
                         'a key generated 3 times is not regenerated again')

    def test_unfinished_goal_auto_resolves_when_review_moves_on(self):
        _write(self.base / 'latest.json', dict(
            state='awaiting_review', changed=True, experiment_id='exp-9',
            goal='Work', day='2027-01-15'))
        with self._payload(True):
            intrinsic_goals.refresh(self.root, NOW)
        _write(self.base / 'latest.json', dict(
            state='completed', changed=False, experiment_id='exp-10', day='2027-01-16'))
        with self._payload(True):
            intrinsic_goals.refresh(self.root, NOW + 3600)
        goal = self_state.load(self.root)['goals'][0]
        self.assertEqual(goal['status'], 'done')


class MaintenanceThrottle(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        (self.root / 'improvement').mkdir(parents=True)

    def test_maybe_maintain_throttles_and_posts_new_goals_once(self):
        with patch('grove_doctor.dashboard_summary',
                   return_value=dict(payload_complete=False, payload_missing=['x.py'])):
            first = consolidation.maybe_maintain(self.root, NOW)
            self.assertIsNotNone(first)
            self.assertEqual(first['new_goals'],
                             ['Restore missing Grove files (payload incomplete: x.py).'])
            second = consolidation.maybe_maintain(self.root, NOW + 60)
            self.assertIsNone(second, 'second pass within the throttle window is skipped')
        import inbox
        goal_items = [i for i in inbox.load(self.root) if i.get('kind') == 'goal']
        self.assertEqual(len(goal_items), 1)

    def test_maintain_now_forces(self):
        result = consolidation.maintain_now(self.root, NOW)
        self.assertIn('summary', result)
        state = self_state.load(self.root)
        self.assertEqual(state['meta']['last_maintenance'], NOW)


class Crystallisation(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.base = self.root / 'improvement'
        self.base.mkdir(parents=True)

    def test_repeated_outcome_crystallises_and_is_idempotent(self):
        rows = [dict(experiment_id='e%d' % i, state='completed', day='2027-01-15')
                for i in range(3)]
        with patch('consolidation._history', return_value=rows):
            first = consolidation.consolidate(self.root, NOW)
            second = consolidation.consolidate(self.root, NOW + 3600)
        self.assertEqual(first['dispositions'], 1)
        self.assertEqual(second, dict(threads=0, dispositions=0, episodes=0))
        patterns = [d for d in self_state.load(self.root)['dispositions']
                    if d['key'] == 'pattern:completed']
        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0]['hits'], 3)
        self.assertIn('Crystallised pattern', patterns[0]['text'])

    def test_failed_outcomes_use_failure_dispositions_not_patterns(self):
        rows = [dict(experiment_id='e%d' % i, state='failed', day='2027-01-15',
                     stop_reason='runner_timeout') for i in range(3)]
        with patch('consolidation._history', return_value=rows):
            consolidation.consolidate(self.root, NOW)
        keys = [d['key'] for d in self_state.load(self.root)['dispositions']]
        self.assertIn('failures:runner_timeout', keys)
        self.assertNotIn('pattern:failed', keys)

    def test_life_summary_in_meta_and_chat_preamble(self):
        self_state.add_commitment(self.root, 'Ship the backup feature')
        rows = [dict(experiment_id='e%d' % i, state='completed', day='2027-01-15')
                for i in range(2)]
        rows.append(dict(experiment_id='e9', state='interrupted', day='2027-01-15'))
        with patch('consolidation._history', return_value=rows):
            consolidation.consolidate(self.root, NOW)
        life = self_state.load(self.root)['meta']['life_summary']
        self.assertIn('completed x2', life)
        self.assertIn('commitments: 1 open', life)
        preamble = self_state.chat_preamble(self.root)
        self.assertIn('Carried history: ' + life[:80], preamble)


if __name__ == '__main__':
    unittest.main()
