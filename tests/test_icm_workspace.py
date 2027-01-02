"""ICM stage workspace scaffolding, checks, archive and read-only restructure."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import icm_core
import icm_workspace


class ICMWorkspace(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name)

    def test_specialist_shape_has_contracts_rules_check_and_passes_walk_test(self):
        built = icm_workspace.build(self.base, 'Weekly note', description='Turn notes into a digest.')
        self.assertEqual(built['shape'], 'specialist')
        self.assertEqual(built['stages'], ['01_draft', '02_check'])
        root = Path(built['path'])
        self.assertTrue(root.joinpath('AGENTS.md').is_file())
        self.assertTrue(root.joinpath('_shared/rules.md').is_file())
        self.assertTrue(root.joinpath('_shared/done.md').is_file())
        self.assertTrue(root.joinpath('_tools/check.py').is_file())
        self.assertTrue(root.joinpath('stages/01_draft/CONTEXT.md').is_file())
        self.assertTrue(root.joinpath('stages/02_check/CONTEXT.md').is_file())
        self.assertIn('(assumed)', root.joinpath('_shared/rules.md').read_text())
        self.assertTrue(built['walk']['ok'], built['walk']['problems'])

    def test_team_shape_refuses_existing_nonempty_folder(self):
        built = icm_workspace.build(self.base, 'Article team', stages=['collect', 'draft', 'edit'])
        self.assertEqual(built['shape'], 'team')
        self.assertEqual(len(built['stages']), 4)
        self.assertTrue(built['walk']['ok'], built['walk']['problems'])
        with self.assertRaises(ValueError):
            icm_workspace.build(self.base, 'Article team', stages=['collect'])

    def test_rejects_invalid_stage_names_and_names(self):
        for stages in ([], ['Bad Name'], ['../escape'], ['a'] * 9):
            with self.subTest(stages=stages), self.assertRaises(ValueError):
                icm_workspace.build(self.base, 'x', stages=stages)
        with self.assertRaises(ValueError):
            icm_workspace.build(self.base, '')

    def test_check_verdicts_status_and_archive(self):
        built = icm_workspace.build(self.base, 'Digest', stages=['draft'])
        root = Path(built['path'])
        output = root / 'stages/01_draft/output/draft.md'
        output.write_text('# Draft\n\nReviewed text.\n')
        self.assertEqual(icm_core.status(root)['current'], '01_draft')
        passed = icm_workspace.check(root, 'SHIP', stage='02_check', detail='All lines pass.')
        self.assertEqual(passed['verdict'], 'pass')
        self.assertTrue(root.joinpath('stages/02_check/output/check.md').read_text().startswith('pass\n'))
        failed = icm_workspace.check(root, 'FIX: missing citation', stage='02_check', detail='Add a source.')
        self.assertTrue(failed['verdict'].startswith('fail: '))
        archived = icm_workspace.archive(root, when=1767225600)
        self.assertEqual(archived['archive'], '_archive/2026-01-01')
        self.assertIn('_archive/2026-01-01/01_draft-draft.md', archived['moved'])
        self.assertTrue(root.joinpath('stages/01_draft/output/.gitkeep').is_file())
        self.assertTrue(icm_core.walk_test(root)['ok'])

    def test_restructure_plan_is_read_only_and_finds_referrers_and_collisions(self):
        root = self.base / 'messy'
        root.mkdir()
        (root / 'AGENTS.md').write_text('# Messy\n\nSee [context](CONTEXT.md) and `notes.md`.\n')
        (root / 'CONTEXT.md').write_text('# Context\n\nRead `notes.md`.\n')
        (root / 'notes.md').write_text('# Notes\n\nStable reference.\n')
        (root / 'context.md').write_text('# Other\n')
        files_before = sorted(str(p.relative_to(root)) for p in root.rglob('*'))
        plan = icm_workspace.plan_restructure(root)
        self.assertFalse(plan['moved'])
        self.assertEqual(sorted(str(p.relative_to(root)) for p in root.rglob('*')), files_before)
        self.assertEqual(plan['roles']['catalog'], 3)
        self.assertEqual(plan['roles']['review'], 1)
        by_path = {row['from']: row for row in plan['proposal']}
        self.assertIn('CONTEXT.md', by_path['notes.md']['referrers'])
        self.assertEqual(plan['collisions'], [['CONTEXT.md', 'context.md']])
        self.assertIn('Proposal only', plan['note'])

    def test_brief_is_fresh_context_for_the_active_stage(self):
        built = icm_workspace.build(self.base, 'Digest', stages=['gather', 'write'])
        root = Path(built['path'])
        (root / 'input/notes.txt').write_text('source material')
        brief = icm_workspace.brief(root)
        self.assertEqual(brief['stage'], '01_gather')
        self.assertIn('ICM stage brief', brief['text'])
        self.assertIn('## Inputs', brief['text'])
        self.assertIn('notes.txt', brief['text'])
        self.assertIn('This run\'s material', brief['text'])
        self.assertEqual(brief['files_read'][0], 'AGENTS.md')
        self.assertLessEqual(brief['chars'], 6000)
        self.assertEqual(brief['status']['current'], None)
        saved = icm_workspace.save_output(root, '# Gathered\n\nThree notes.\n')
        self.assertEqual(saved['path'], 'stages/01_gather/output/output.md')
        self.assertEqual(saved['status']['current'], '01_gather')
        self.assertEqual(icm_workspace.brief(root)['stage'], '02_write')
        self.assertIn('earlier output', icm_workspace.brief(root)['text'])

    def test_save_output_guards_and_names(self):
        built = icm_workspace.build(self.base, 'Digest', stages=['draft'])
        root = Path(built['path'])
        for bad in ('', '   '):
            with self.assertRaises(ValueError):
                icm_workspace.save_output(root, bad)
        with self.assertRaisesRegex(ValueError, 'check stage'):
            icm_workspace.save_output(root, 'text', stage='02_check')
        with self.assertRaises(ValueError):
            icm_workspace.save_output(root, 'text', stage='99_missing')
        saved = icm_workspace.save_output(root, 'Body without newline', filename='../Odd Name')
        self.assertEqual(saved['path'], 'stages/01_draft/output/odd-name.md')
        self.assertTrue((root / saved['path']).read_text().endswith('\n'))
        with self.assertRaises(ValueError):
            icm_workspace.save_output(root, 'x' * (icm_core.MAX_FILE_BYTES + 1))

    def test_system_map_is_read_only_and_readable(self):
        built = icm_workspace.build(self.base, 'Digest', stages=['draft'])
        root = Path(built['path'])
        before = sorted(str(p.relative_to(root)) for p in root.rglob('*'))
        mapped = icm_workspace.system_map(root)
        self.assertEqual(sorted(str(p.relative_to(root)) for p in root.rglob('*')), before)
        self.assertFalse(mapped['moved'])
        self.assertIn('# System map', mapped['text'])
        self.assertIn('## Stages', mapped['text'])
        self.assertIn('## Roles', mapped['text'])
        self.assertIn('AGENTS.md', mapped['entry_points'])
        self.assertEqual(icm_workspace.system_map(root, budget_chars=200)['text'][-len('[system map truncated]'):],
                         '[system map truncated]')


if __name__ == '__main__':
    unittest.main()
