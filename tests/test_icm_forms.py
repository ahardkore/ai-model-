"""The five ICM forms: scaffolding, detection and structural checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import icm_core
import icm_forms


class BuildForms(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name)

    def build(self, name, form, **extra):
        return icm_forms.build_form(self.base, name, form, **extra)

    def test_every_form_builds_passes_walk_and_structure(self):
        for form in icm_forms.FORMS:
            with self.subTest(form=form):
                built = self.build(f'{form} demo', form,
                                   stages=['draft'] if form == 'pipeline' else None)
                root = Path(built['path'])
                self.assertEqual(built['form'], form)
                self.assertTrue(built['walk']['ok'], built['walk']['problems'])
                self.assertTrue(built['checks']['ok'], built['checks']['problems'])
                self.assertEqual(icm_forms.detect_form(root), form)
                self.assertTrue((root / 'AGENTS.md').is_file())
                self.assertTrue((root / 'CONTEXT.md').is_file())
                self.assertTrue((root / '_tools/index.py').is_file())
                self.assertTrue((root / '_tools/check.py').is_file())
                report = icm_forms.forms_report(root)
                self.assertTrue(report['ok'], report['walk']['problems'] + report['checks']['problems'])
                self.assertEqual(report['form'], form)

    def test_library_has_a_record_stamp_and_lifecycle(self):
        root = Path(self.build('clients', 'library')['path'])
        stamp = root / '_templates/record/CONTEXT.md'
        self.assertTrue(stamp.is_file())
        self.assertIn('briefed', stamp.read_text())
        self.assertTrue((root / 'records/_index.md').is_file())
        record = root / 'records' / 'acme' / 'CONTEXT.md'
        record.parent.mkdir(parents=True)
        record.write_text('---\ntype: record\n---\n\n# Acme\n\n- 2027-01-01: first call\n')
        checks = icm_forms.check_form(root, 'library')
        self.assertFalse(checks['ok'])
        self.assertIn('no `status:`', checks['problems'][0])
        record.write_text('---\ntype: record\nstatus: active\n---\n\n# Acme\n\n- 2027-01-01: first call\n')
        self.assertTrue(icm_forms.check_form(root, 'library')['ok'])

    def test_bundle_carries_schema_keep_out_and_typed_notes(self):
        root = Path(self.build('course notes', 'bundle')['path'])
        self.assertTrue((root / '_meta/schema.md').is_file())
        self.assertTrue((root / '_meta/keep-out.txt').is_file())
        for shelf in ('sources', 'concepts', 'plans', 'claims'):
            self.assertTrue((root / shelf / 'CONTEXT.md').is_file(), shelf)
        note = root / 'concepts' / 'envelopes.md'
        note.write_text('# Envelopes\n\nNo frontmatter.\n')
        checks = icm_forms.check_form(root, 'bundle')
        self.assertFalse(checks['ok'])
        self.assertTrue(any('no `type:`' in problem for problem in checks['problems']))
        note.write_text('---\ntype: concept\n---\n\n# Envelopes\n')
        self.assertTrue(icm_forms.check_form(root, 'bundle')['ok'])

    def test_bundle_structure_check_runs_the_quote_check(self):
        root = Path(self.build('quoted', 'bundle')['path'])
        (root / 'sources/raw/interview.txt').write_text('[00:10] I budget with envelopes.\n')
        (root / 'concepts/envelopes.md').write_text(
            '---\ntype: concept\n---\n\n# Envelopes\n\n## In their words\n\n'
            '- "I budget with envelopes" (interview 00:10)\n')
        self.assertTrue(icm_forms.check_form(root, 'bundle')['ok'])
        (root / 'concepts/envelopes.md').write_text(
            '---\ntype: concept\n---\n\n# Envelopes\n\n## In their words\n\n'
            '- "I never budget" (interview 00:10)\n')
        checks = icm_forms.check_form(root, 'bundle')
        self.assertFalse(checks['ok'])
        self.assertTrue(any('not found' in problem for problem in checks['problems']))

    def test_context_map_requires_typed_and_scored_nodes(self):
        root = Path(self.build('org', 'context-map')['path'])
        process = root / 'teams' / 'marketing' / 'processes' / 'brief.md'
        process.parent.mkdir(parents=True)
        process.write_text('---\ntype: process\n---\n\n# Brief\n')
        checks = icm_forms.check_form(root, 'context-map')
        self.assertFalse(checks['ok'])
        self.assertTrue(any('value' in problem for problem in checks['problems']))
        process.write_text('---\ntype: process\nvalue: 4\npain: 4\nai-level: L1\n---\n\n# Brief\n')
        self.assertTrue(icm_forms.check_form(root, 'context-map')['ok'])

    def test_system_map_cards_need_a_change_impact_section(self):
        root = Path(self.build('repo map', 'system-map')['path'])
        card = root / 'objects' / 'core' / 'store.md'
        card.parent.mkdir(parents=True)
        card.write_text('---\ntype: object\nstatus: stub\n---\n\n# Store\n')
        checks = icm_forms.check_form(root, 'system-map')
        self.assertFalse(checks['ok'])
        self.assertTrue(any('If you change this' in problem for problem in checks['problems']))
        card.write_text('---\ntype: object\nstatus: stub\n---\n\n# Store\n\n'
                        '## If you change this\n\n- **Hits:** checkouts\n- **Does not hit:** billing\n')
        self.assertTrue(icm_forms.check_form(root, 'system-map')['ok'])

    def test_unknown_form_and_existing_folder_are_refused(self):
        with self.assertRaises(ValueError):
            self.build('x', 'blueprint')
        self.build('taken', 'library')
        with self.assertRaises(ValueError):
            self.build('taken', 'library')

    def test_pipeline_form_delegates_to_the_stage_builder(self):
        built = self.build('weekly', 'pipeline', stages=['gather', 'write'])
        self.assertEqual(built['shape'], 'team')
        self.assertEqual(built['form'], 'pipeline')
        self.assertEqual(len(built['stages']), 3)


if __name__ == '__main__':
    unittest.main()
