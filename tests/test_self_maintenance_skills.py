"""Self-maintenance catalog: shape, deterministic selection, subconscious wiring."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import self_maintenance_skills


class SelfMaintenanceCatalogTests(unittest.TestCase):
    def test_catalog_shape_and_bounds(self):
        rows = self_maintenance_skills.catalog()
        self.assertEqual(len(rows), 24)
        ids = [row['id'] for row in rows]
        self.assertEqual(len(set(ids)), 24)
        self.assertEqual(len({row['title'] for row in rows}), 24)
        for key, (title, description, guidance, triggers) in self_maintenance_skills._SKILLS.items():
            self.assertTrue(key.startswith('maint-'))
            self.assertTrue(title and description and guidance)
            self.assertLessEqual(len(guidance), 240)
            self.assertGreaterEqual(len(triggers), 4)
            self.assertEqual((title, description),
                             next((r['title'], r['description']) for r in rows if r['id'] == key))

    def test_inbox_and_failure_context_selects_triage_skills(self):
        chosen = self_maintenance_skills.select('many unread inbox items and repeated failure patterns')
        self.assertIn('maint-inbox-triage', chosen)
        self.assertIn('maint-failure-triage', chosen)

    def test_empty_context_uses_defaults(self):
        self.assertEqual(self_maintenance_skills.select(''),
                         ['maint-state-hygiene', 'maint-coherence-check'])

    def test_contextual_is_bounded_and_never_copies_input(self):
        text = self_maintenance_skills.contextual('zzqqxx digest with secret-token-123')
        self.assertTrue(text.startswith('Grove self-maintenance skills (advisory): '))
        self.assertNotIn('secret-token-123', text)
        self.assertNotIn('zzqqxx', text)
        self.assertLessEqual(len(text), 600)
        self.assertEqual(text, self_maintenance_skills.contextual('zzqqxx digest with secret-token-123'),
                         'selection is deterministic')


class SubconsciousWiringTests(unittest.TestCase):
    def _state(self):
        return dict(
            threads=[dict(text='repeated inbox failures need triage')],
            dispositions=[dict(key='pattern:offline', text='offline failures recur')],
            goals=[dict(text='reduce failures', status='queued')],
            episodes=[dict(key='run-1', text='consolidation ran twice')],
            meta={})

    def test_digest_and_crystallise_prompts_carry_guidance(self):
        import subconscious
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _payload, prompt, _has = subconscious._digest_inputs(root, self._state())
            self.assertIn('Grove self-maintenance skills (advisory):', prompt)
            self.assertIn('Write the digest now', prompt)
            self.assertLessEqual(len(prompt), 3650)
            _payload, prompt, _has, _count, _fp = subconscious._crystallise_inputs(root, self._state())
            self.assertIn('Grove self-maintenance skills (advisory):', prompt)
            self.assertIn('Name the recurring patterns now', prompt)
            self.assertLessEqual(len(prompt), 3650)

    def test_maintenance_guidance_is_fail_silent(self):
        import subconscious
        self.assertTrue(subconscious._maintenance_guidance('digest coherence conflict')
                        .startswith('Grove self-maintenance skills (advisory): '))
        self.assertTrue(subconscious._maintenance_guidance(None))


if __name__ == '__main__':
    unittest.main()
