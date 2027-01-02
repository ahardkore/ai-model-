"""The offline map: a self-contained, network-free HTML view of one workspace."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import icm_forms
import icm_viz


class OfflineMap(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(icm_forms.build_form(Path(self.folder.name), 'course notes', form='bundle')['path'])
        (self.root / 'concepts/envelopes.md').write_text(
            '---\ntype: concept\ndescription: envelopes\n---\n\n# Envelopes\n\n'
            'See [the plan](../plans/course.md).\n')
        (self.root / 'plans/course.md').write_text(
            '---\ntype: plan\n---\n\n# Course\n\n- [Envelopes](../concepts/envelopes.md)\n')

    def test_page_is_self_contained_and_draws_notes_and_links(self):
        page = icm_viz.render(self.root)
        self.assertTrue(page.startswith('<!DOCTYPE html>'))
        self.assertIn('<svg', page)
        self.assertIn('<circle', page)
        self.assertIn('<line', page)
        self.assertIn('Envelopes', page)
        self.assertNotIn('script src', page)
        for marker in ('cdn.jsdelivr', 'unpkg', 'googleapis', 'https://cdn'):
            self.assertNotIn(marker, page)
        self.assertEqual(page.count('<circle'), len([rel for rel, _ in _notes(self.root)]))

    def test_write_puts_the_map_beside_the_notes(self):
        written = icm_viz.write(self.root, report=icm_forms.forms_report(self.root))
        self.assertEqual(written['path'], '_map.html')
        self.assertTrue((self.root / '_map.html').is_file())
        self.assertGreater(written['chars'], 500)
        self.assertNotIn('_map.html', [rel for rel, _ in _notes(self.root)])

    def test_report_problems_appear_on_the_page(self):
        report = icm_forms.forms_report(self.root)
        report['checks']['problems'].append('a made-up structural problem')
        page = icm_viz.render(self.root, report=report)
        self.assertIn('a made-up structural problem', page)
        report['checks']['problems'] = []
        self.assertIn('Walk test and structure checks pass.', icm_viz.render(self.root, report=report))

    def test_stages_and_records_appear_when_present(self):
        pipeline = Path(icm_forms.build_form(Path(self.folder.name), 'weekly', form='pipeline',
                                             stages=['gather'])['path'])
        page = icm_viz.render(pipeline)
        self.assertIn('01_gather', page)
        self.assertIn('02_check', page)
        library = Path(icm_forms.build_form(Path(self.folder.name), 'clients', form='library')['path'])
        record = library / 'records/acme/CONTEXT.md'
        record.parent.mkdir(parents=True)
        record.write_text('---\ntype: record\nstatus: active\n---\n\n# Acme\n')
        page = icm_viz.render(library)
        self.assertIn('Records (1)', page)
        self.assertIn('active', page)

    def test_missing_workspace_is_refused(self):
        with self.assertRaises(ValueError):
            icm_viz.render(self.root / 'nope')


def _notes(root):
    import icm_core
    return [(rel, full) for rel, full in icm_core._iter_files(root)
            if rel.endswith('.md') and Path(rel).name.lower() not in icm_viz.CATALOGS
            and not rel.startswith(('_templates/', '_archive/'))]


if __name__ == '__main__':
    unittest.main()
