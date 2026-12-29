"""Dashboard/installer wiring invariants beyond single-feature tests.

- Every ``apiRequest("...")`` action used by web/*.js must be named by
  some root Python handler (no orphan frontend calls).
- Every ``$("id")`` referenced by web/*.js must exist in dashboard.html
  or be provably runtime-created (allowlisted below with the mechanism
  asserted, so the allowlist cannot rot silently).
- Installer workflows must run on current action majors and resolve
  the version from the repo-root VERSION file (single source of truth
  shared with build_release._resolve_version).
"""
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent

# JS-referenced ids that are not in static dashboard.html, with the
# runtime mechanism that creates them (asserted in the test below):
#   steps, merges  — initializeStudioControls() in web/dashboard.js
#                    builds these inputs into #dims on first studio use.
#   assetVersions  — dashboard_assets.py injects the script tag into
#                    the served HTML; editor_loader.js null-guards it.
RUNTIME_CREATED_IDS = {'steps', 'merges', 'assetVersions'}


def _read(path):
    return path.read_text(errors='replace')


class FrontendWiringTests(unittest.TestCase):
    def test_js_api_actions_have_python_handlers(self):
        actions = set()
        for js in (ROOT / 'web').glob('*.js'):
            actions |= set(re.findall(r'apiRequest\("([A-Za-z0-9_]+)"',
                                      _read(js)))
        self.assertGreater(len(actions), 30)
        python_text = ''.join(_read(p) for p in ROOT.glob('*.py'))
        orphans = sorted(
            a for a in actions
            if ("'%s'" % a) not in python_text
            and ('"%s"' % a) not in python_text)
        self.assertEqual(orphans, [])

    def test_js_dom_ids_exist_or_are_runtime_created(self):
        html = _read(ROOT / 'dashboard.html')
        html_ids = set(re.findall(r'id="([^"]+)"', html))
        js_ids = set()
        for js in (ROOT / 'web').glob('*.js'):
            js_ids |= set(re.findall(r'\$\("([A-Za-z0-9_]+)"\)', _read(js)))
        missing = js_ids - html_ids - RUNTIME_CREATED_IDS
        self.assertEqual(sorted(missing), [])
        # The allowlist mechanisms must still exist as described.
        dashboard_js = _read(ROOT / 'web' / 'dashboard.js')
        self.assertIn('initializeStudioControls', dashboard_js)
        self.assertIn('steps: 1500', dashboard_js)
        self.assertIn('merges: 0', dashboard_js)
        self.assertIn('i.id = key', dashboard_js)
        self.assertIn('assetVersions',
                      _read(ROOT / 'dashboard_assets.py'))


class WorkflowWiringTests(unittest.TestCase):
    WORKFLOWS = ('tests.yml', 'build-installers.yml',
                 'publish-installers.yml')

    def _workflow(self, name):
        return _read(ROOT / '.github' / 'workflows' / name)

    def test_no_legacy_action_majors(self):
        legacy = re.compile(
            r'actions/(?:checkout|setup-python|setup-node|'
            r'upload-artifact|download-artifact)@v[0-6]\b')
        for name in self.WORKFLOWS:
            with self.subTest(workflow=name):
                self.assertIsNone(legacy.search(self._workflow(name)),
                                  name)

    def test_installer_workflows_resolve_version_from_file(self):
        for name in ('build-installers.yml', 'publish-installers.yml'):
            with self.subTest(workflow=name):
                text = self._workflow(name)
                self.assertIn('steps.ver.outputs.version', text)
                self.assertIn("< VERSION", text)
                self.assertNotIn("default: '1.1.0'", text)

    def test_version_file_is_semver_and_builder_uses_it(self):
        import importlib.util
        version = (ROOT / 'VERSION').read_text().strip()
        self.assertRegex(version, r'^\d+\.\d+\.\d+$')
        spec = importlib.util.spec_from_file_location(
            'release_builder',
            ROOT / 'ai-model-deliverables' / 'packaging' / 'build_release.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        self.assertEqual(builder._resolve_version(ROOT), version)
        self.assertEqual(builder._resolve_version(ROOT, '9.9.9'), '9.9.9')
        with TemporaryDirectory() as folder:
            with self.assertRaises(SystemExit):
                builder._resolve_version(Path(folder))


if __name__ == '__main__':
    unittest.main()
