"""Drive energies: signal-driven targets, decay, curiosity gating."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import drives
import inbox
import intrinsic_goals
import self_state

NOW = 1800000000.0  # 2027-01-15


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content))


def _complete():
    return patch('grove_doctor.dashboard_summary',
                 return_value=dict(payload_complete=True, payload_missing=[]))


def _incomplete():
    return patch('grove_doctor.dashboard_summary',
                 return_value=dict(payload_complete=False, payload_missing=['lamq88.py']))


class DrivesTest(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.base = self.root / 'improvement'
        self.base.mkdir(parents=True)

    def _stored(self, name):
        return self_state.load(self.root)['meta']['drives'][name]['energy']

    def test_defaults_are_baseline(self):
        state = self_state.load(self.root)
        self.assertEqual(drives.current(state, NOW),
                         {name: 0.5 for name in drives.NAMES})
        public = drives.public(self.root)
        self.assertEqual(public['care'], 0.5)
        self.assertEqual(public['updated_at'], '')

    def test_care_rises_when_runner_blocked_and_falls_when_clear(self):
        _write(self.base / 'idle-scheduler.json', dict(state='needs_runner_setup'))
        with _complete():
            energies = drives.update(self.root, NOW)
        self.assertGreater(energies['care'], 0.6)
        _write(self.base / 'idle-scheduler.json', dict(state='completed'))
        with _complete():
            lowered = drives.update(self.root, NOW + 3600)
        self.assertLess(lowered['care'], energies['care'])

    def test_care_rises_with_incomplete_payload_and_repairs(self):
        with _incomplete():
            energies = drives.update(self.root, NOW, repair_count=0)
        self.assertGreater(energies['care'], 0.6)
        clean_coherence = energies['coherence']
        with _complete():
            energies = drives.update(self.root, NOW + 60, repair_count=2)
        self.assertGreater(energies['care'], 0.6)
        self.assertLess(energies['coherence'], clean_coherence,
                        'outstanding repairs depress coherence')

    def test_completion_rises_when_review_pending(self):
        _write(self.base / 'latest.json', dict(
            state='awaiting_review', changed=True, experiment_id='e9', day='2027-01-15'))
        with _complete():
            energies = drives.update(self.root, NOW)
        self.assertGreater(energies['completion'], 0.6)

    def test_decay_toward_baseline_is_read_only(self):
        with _incomplete():
            drives.update(self.root, NOW)
        stored = self._stored('care')
        state = self_state.load(self.root)
        decayed = drives.current(state, NOW + 30 * 86400)['care']
        self.assertLess(abs(decayed - 0.5), abs(stored - 0.5))
        self.assertEqual(self._stored('care'), stored, 'decay does not rewrite storage')

    def test_repeated_updates_stay_bounded(self):
        with _incomplete():
            for step in range(12):
                energies = drives.update(self.root, NOW + step * 3600, repair_count=3)
        for name in drives.NAMES:
            self.assertGreaterEqual(energies[name], 0.0)
            self.assertLessEqual(energies[name], 1.0)

    def test_malformed_drive_meta_tolerated(self):
        state = self_state.load(self.root)
        state['meta'] = dict(drives=dict(care=dict(energy='high', updated_at='soon'),
                                         completion='junk'))
        self_state.save(self.root, state)
        energies = drives.current(self_state.load(self.root), NOW)
        self.assertEqual(energies['care'], 0.5)
        self.assertEqual(energies['completion'], 0.5)


class CuriosityGateTest(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        (self.root / 'improvement').mkdir(parents=True)
        for i in range(3):
            inbox.post(self.root, 'attention', 'Attention item %d' % i, key='a%d' % i)

    def _set_curiosity(self, energy):
        state = self_state.load(self.root)
        meta = state.get('meta') if isinstance(state.get('meta'), dict) else {}
        meta['drives'] = {name: dict(energy=energy if name == 'curiosity' else 0.5,
                                     updated_at=NOW) for name in drives.NAMES}
        state['meta'] = meta
        self_state.save(self.root, state)

    def test_low_curiosity_suppresses_curiosity_goal(self):
        self._set_curiosity(0.1)
        with _complete():
            intrinsic_goals.refresh(self.root, NOW)
        keys = [g['key'] for g in self_state.load(self.root)['goals']]
        self.assertNotIn('curiosity-inbox', keys)

    def test_high_curiosity_allows_curiosity_goal(self):
        self._set_curiosity(0.1)
        with _complete():
            intrinsic_goals.refresh(self.root, NOW)
        self._set_curiosity(0.9)
        with _complete():
            new, _state = intrinsic_goals.refresh(self.root, NOW + 60)
        self.assertIn('curiosity-inbox', [g['key'] for g in new])
        goal = [g for g in new if g['key'] == 'curiosity-inbox'][0]
        self.assertEqual(goal['priority'], 2)

    def test_health_goal_priority_scales_with_care(self):
        state = self_state.load(self.root)
        meta = state.get('meta') if isinstance(state.get('meta'), dict) else {}
        meta['drives'] = {name: dict(energy=0.95 if name == 'care' else 0.5,
                                     updated_at=NOW) for name in drives.NAMES}
        state['meta'] = meta
        self_state.save(self.root, state)
        with _incomplete():
            new, _state = intrinsic_goals.refresh(self.root, NOW)
        goal = [g for g in new if g['key'] == 'health-payload'][0]
        self.assertEqual(goal['priority'], 4)

    def test_disposition_done_nudges_completion_up(self):
        with _incomplete():
            intrinsic_goals.refresh(self.root, NOW)
        goal = [g for g in self_state.load(self.root)['goals']
                if g['key'] == 'health-payload'][0]
        before = drives.current(self_state.load(self.root))['completion']
        intrinsic_goals.disposition(self.root, goal['id'], 'done')
        after = self_state.load(self.root)['meta']['drives']['completion']['energy']
        self.assertGreater(after, before)


if __name__ == '__main__':
    unittest.main()
