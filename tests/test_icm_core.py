"""Sandboxed markdown workspaces, layered context loading and walk tests."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import icm_core


class SafeRelative(unittest.TestCase):
    def test_accepts_normal_paths_and_root(self):
        self.assertEqual(icm_core.safe_relative('.'), '.')
        self.assertEqual(icm_core.safe_relative('people/ada.md'), 'people/ada.md')
        self.assertEqual(icm_core.safe_relative('./topics//prefs.md'), 'topics/prefs.md')

    def test_rejects_traversal_absolute_backslash_and_control(self):
        for bad in ('../escape.md', 'a/../../b', '/etc/passwd', 'C:\\x', 'a\\b', 'a\x00b', '\x1b[2J'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                icm_core.safe_relative(bad)
        with self.assertRaises(ValueError):
            icm_core.safe_relative('', allow_root=False)


class WorkspacePrimitives(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.ws = icm_core.Workspace(Path(self.folder.name))

    def test_write_edit_read_grep_and_accounting(self):
        self.assertTrue(self.ws.write_file('AGENTS.md', '# Catalog\n\nRoute to shelves.\n').startswith('Created'))
        self.ws.write_file('topics/prefs.md', '- Preference: metric units\n')
        self.assertTrue(self.ws.edit_file('topics/prefs.md', 'metric', 'imperial').startswith('Overwrote'))
        self.assertIn('imperial', self.ws.read_file('topics/prefs.md'))
        self.assertIn('Preference', self.ws.grep('preference', 'topics/*.md'))
        self.assertEqual(self.ws.reads, ['topics/prefs.md'])
        self.assertEqual(self.ws.stats()['files'], 2)
        self.assertIn('does not appear', self.ws.edit_file('topics/prefs.md', 'nonexistent phrase', 'X'))

    def test_symlink_and_path_escape_are_refused(self):
        outside = Path(self.folder.name).parent / 'icm-outside-should-not-exist.txt'
        outside.write_text('secret')
        self.addCleanup(outside.unlink, missing_ok=True)
        os.symlink(str(outside), str(Path(self.folder.name) / 'leak.md'))
        with self.assertRaisesRegex(ValueError, 'escapes the workspace'):
            self.ws.write_file('leak.md', 'overwrite')
        with self.assertRaisesRegex(ValueError, 'escapes the workspace'):
            self.ws.read_file('leak.md')
        with self.assertRaisesRegex(ValueError, 'escapes the workspace'):
            self.ws.write_file('../escaped.md', 'bad')

    def test_file_and_total_caps(self):
        self.assertIn('64 KiB', self.ws.write_file('big.md', 'x' * (icm_core.MAX_FILE_BYTES + 1)))
        tiny = icm_core.Workspace(self.ws.root, max_total_bytes=100)
        self.assertTrue(tiny.write_file('a.md', 'x' * 60).startswith('Created'))
        self.assertIn('size limit', tiny.write_file('b.md', 'y' * 60))

    def test_context_bundle_respects_budget_and_records_reads(self):
        self.ws.write_file('AGENTS.md', '# Catalog\n' + 'a' * 400)
        self.ws.write_file('topics/one.md', '- Preference: metric units\n')
        bundle = icm_core.context_bundle(self.ws, ['AGENTS.md', 'topics/one.md'], 120)
        self.assertLessEqual(bundle['chars'], 120)
        self.assertTrue(bundle['truncated'])
        self.assertEqual(bundle['files_read'], ['AGENTS.md'])
        self.assertNotIn('metric units', bundle['text'])

    def test_index_is_generated_and_never_hand_edited(self):
        self.ws.write_file('AGENTS.md', '# Catalog\n')
        self.ws.write_file('topics/prefs.md', '---\ntitle: Preferences\nstatus: active\n---\n\n# Preferences\n\n- metric\n')
        self.assertTrue(icm_core.index(self.ws.root, recursive=True).startswith('Created'))
        text = (Path(self.ws.root) / '_index.md').read_text()
        self.assertTrue(text.startswith(icm_core.INDEX_MARKER))
        self.assertIn('[Preferences](topics/prefs.md)', text)
        self.assertTrue(icm_core.walk_test(self.ws.root)['generated_index_ok'])
        (Path(self.ws.root) / '_index.md').write_text('# Hand written\n')
        self.assertFalse(icm_core.walk_test(self.ws.root)['generated_index_ok'])


class NestedWorkspaceLinks(unittest.TestCase):
    def test_nested_workspace_contracts_resolve_inside_their_own_folder(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            inner = root / 'jobs' / 'digest'
            ws = icm_core.Workspace(root)
            ws.mkdir('jobs/digest/_shared')
            ws.write_file('jobs/digest/_shared/rules.md', '# Rules\n')
            ws.write_file('jobs/digest/stages/01_draft/CONTEXT.md',
                          '# 01_draft\n\n## Inputs\n- Every run: `../../_shared/rules.md`\n'
                          '## Process\n1. Draft.\n## Outputs\n- `output/draft.md`\n## Check\nA person reads it.\n')
            self.assertEqual(icm_core.links(root), [])
            self.assertEqual(icm_core.links(inner), [])


class WalkTest(unittest.TestCase):
    def test_accepts_complete_small_workspace_and_reports_status(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            ws = icm_core.Workspace(root)
            ws.write_file('AGENTS.md', '# Entry\n\n| Path | Holds |\n|---|---|\n| `stages/` | work |\n')
            ws.write_file('CONTEXT.md', '# Routing\n\n## Inputs\n- This run: `stages/01_work/output/`\n'
                          '## Process\n1. Do the work.\n## Outputs\n- `work.md`\n## Check\nA person reads it.\n')
            ws.mkdir('stages/01_work/output')
            ws.write_file('stages/01_work/output/work.md', '# Draft\n')
            ws.write_file('stages/01_work/output/check.md', 'pass\n')
            result = icm_core.walk_test(root)
            self.assertTrue(result['ok'], result['problems'])
            self.assertEqual(result['status']['current'], '01_work')
            self.assertEqual(result['status']['verdict'], 'pass')
            self.assertEqual(result['entry']['lines'], 5)

    def test_flags_broken_links_missing_sections_and_oversized_catalog(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            ws = icm_core.Workspace(root)
            ws.write_file('AGENTS.md', '# Entry\n\n' + '\n'.join(f'line {i}' for i in range(70)))
            ws.write_file('stages/01_work/CONTEXT.md', '# Contract\n\n## Inputs\n- This run: `../missing/file.md`\n')
            result = icm_core.walk_test(root)
            self.assertFalse(result['ok'])
            joined = ' '.join(result['problems'])
            self.assertIn('AGENTS.md has', joined)
            self.assertIn('Broken path', joined)
            self.assertIn('missing the process section', joined)
            self.assertTrue(result['broken_links'])


if __name__ == '__main__':
    unittest.main()
