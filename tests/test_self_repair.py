"""Self-repair diagnostics: propose first, apply on owner say-so."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import self_repair
import self_state


class SelfRepair(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.base = self.root / 'improvement'
        self.base.mkdir(parents=True)

    def _seed_good_self(self, identity):
        state = self_state.load(self.root)
        state['identity'] = identity
        self_state.save(self.root, state)
        self_state.save(self.root, self_state.load(self.root))  # populate .bak with same identity

    def test_corrupt_primary_proposes_restore_and_apply_uses_backup(self):
        self._seed_good_self('Backup-worthy identity.')
        (self.base / 'self.json').write_text('garbage{{{')
        proposals = {p['id']: p for p in self_repair.diagnose(self.root)}
        self.assertIn('self-restore-backup', proposals)
        self.assertTrue(proposals['self-restore-backup']['fixable'])
        result = self_repair.apply_fix(self.root, 'self-restore-backup')
        self.assertTrue(result['applied'])
        self.assertEqual(self_state.load(self.root)['identity'], 'Backup-worthy identity.')
        dispositions = self_state.load(self.root)['dispositions']
        self.assertTrue(any(d['key'] == 'repair:restore_self_backup' for d in dispositions))

    def test_unrecoverable_self_proposes_reset(self):
        (self.base / 'self.json').write_text('broken')
        (self.base / 'self.json.bak').write_text('also broken')
        proposals = {p['id']: p for p in self_repair.diagnose(self.root)}
        self.assertIn('self-reset', proposals)
        result = self_repair.apply_fix(self.root, 'self-reset')
        self.assertTrue(result['applied'])
        self.assertEqual(self_state.load(self.root)['identity'], self_state.DEFAULT_IDENTITY)
        self.assertTrue(list(self.base.glob('self.json.corrupt-*')))

    def test_invalid_scheduler_state_proposal_and_reset(self):
        (self.base / 'idle-scheduler.json').write_text(json.dumps(
            dict(state='configuration_error', budget_invalid=True)))
        proposals = {p['id']: p for p in self_repair.diagnose(self.root)}
        self.assertIn('scheduler-reset', proposals)
        self_repair.apply_fix(self.root, 'scheduler-reset')
        self.assertFalse((self.base / 'idle-scheduler.json').exists())
        self.assertNotIn('scheduler-reset',
                         {p['id'] for p in self_repair.diagnose(self.root)})

    def test_corrupt_inbox_proposal(self):
        (self.base / 'inbox.json').write_text('{"not": "a list"}')
        proposals = {p['id']: p for p in self_repair.diagnose(self.root)}
        self.assertIn('inbox-reset', proposals)
        self_repair.apply_fix(self.root, 'inbox-reset')
        import inbox
        self.assertTrue(inbox.load(self.root),
                        'a fresh valid inbox exists (holding the repair record itself)')
        self.assertNotIn('inbox-reset', {p['id'] for p in self_repair.diagnose(self.root)})

    def test_payload_proposal_is_manual_only(self):
        with patch('grove_doctor.dashboard_summary',
                   return_value=dict(payload_complete=False, payload_missing=['lamq88.py'])):
            proposals = {p['id']: p for p in self_repair.diagnose(self.root)}
            self.assertIn('payload-missing', proposals)
            self.assertFalse(proposals['payload-missing']['fixable'])
            with self.assertRaises(ValueError):
                self_repair.apply_fix(self.root, 'payload-missing')

    def test_unknown_proposal_raises(self):
        with self.assertRaises(ValueError):
            self_repair.apply_fix(self.root, 'no-such-fix')

    def test_apply_posts_inbox_record(self):
        (self.base / 'idle-scheduler.json').write_text('broken')
        self_repair.apply_fix(self.root, 'scheduler-reset')
        import inbox
        items = inbox.load(self.root)
        self.assertTrue(any(i.get('kind') == 'self_repair' for i in items))


if __name__ == '__main__':
    unittest.main()
