"""Installer payloads include the current UI, workers and required static data."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('release_builder',ROOT/'ai-model-deliverables/packaging/build_release.py')
BUILDER=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class ReleasePackaging(unittest.TestCase):
    def test_runtime_payload_has_assets_entrypoints_and_no_owner_data(self):
        names={name for _,name in BUILDER.release_files(ROOT)}
        for required in ('research_runtime_setup.py','web_access.py','web_documents.py','web_document_worker.py','browser_access.py','browser_worker.py','research_tasks.py','internet_research.py','dashboard_research.py','web/research.js','application_cli.py','application_planning.py','project_dependencies.py','web/applications.js','dashboard.py','grove_update.py','web/activity.js','web/autonomy_settings.js',
                         'web/dashboard.css','improvement.json','geo32.py','releases/v0.32/atlas.json',
                         'file_locks.py','autonomy_admin.py','cluster_worker.py','book_job_worker.py',
                         'training_data_worker.py','studio_train.py','peripheral_process.py','worker_queue.py'):
            self.assertIn(required,names)
        self.assertNotIn('settings.json',names)
        self.assertNotIn('cluster.json',names)
        self.assertFalse(any(name.endswith(('.db','.sqlite3')) or name.startswith(('models/','grove-data/','installer-build/')) for name in names))
        self.assertEqual(len(names),len(BUILDER.release_files(ROOT)))

    def test_builder_rejects_non_release_versions(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(SystemExit):BUILDER.build(ROOT,'../bad',folder)

    def test_status_reports_unavailable_load_without_posix_api(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import dashboard
        with patch.object(dashboard,'bot',SimpleNamespace(engine=None,loaded=False),create=True), \
             patch.object(dashboard,'timings',[],create=True), \
             patch.object(dashboard,'report',return_value={}), \
             patch.object(dashboard.os,'getloadavg',side_effect=AttributeError('Not on Windows'),create=True):
            self.assertIsNone(dashboard.status()['load'])


    def test_installers_provision_shared_research_requirements_and_chromium(self):
        packaging=ROOT/'ai-model-deliverables/packaging'
        windows=(packaging/'windows/build-windows.ps1').read_text()
        pi=(packaging/'pi/install-pi.sh').read_text()
        for installer in (windows,pi):
            self.assertIn('requirements.txt',installer)
            self.assertIn('research_runtime_setup.py',installer)
            self.assertNotIn('$PINS',installer)
        self.assertIn('playwright install chromium',windows)
        self.assertIn('$LASTEXITCODE -ne 0',windows)
        self.assertIn('playwright install --with-deps chromium || fail',pi)
        self.assertLess(pi.index('research_runtime_setup.py'),pi.index('# Make the active link'))
        self.assertIn('PLAYWRIGHT_BROWSERS_PATH=%HERE%browsers',(packaging/'windows/Grove.cmd').read_text())
        self.assertIn('DestDir: "{app}\\browsers"',(packaging/'windows/grove.iss').read_text())


    def test_research_readiness_checks_models_and_browser_and_closes_on_failure(self):
        from unittest.mock import patch
        from research_runtime_setup import main
        with patch('rapidocr.RapidOCR') as ocr,patch('playwright.sync_api.sync_playwright') as driver:
            browser=driver.return_value.__enter__.return_value.chromium.launch.return_value
            browser.new_page.return_value.locator.return_value.inner_text.return_value='Grove browser ready'
            main();ocr.assert_called_once();browser.close.assert_called_once()
            browser.close.reset_mock()
            browser.new_page.side_effect=RuntimeError('broken browser')
            with self.assertRaisesRegex(RuntimeError,'broken browser'):main()
            browser.close.assert_called_once()
