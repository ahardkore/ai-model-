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
        for required in ('dashboard.py','grove_update.py','web/activity.js','web/autonomy_settings.js',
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
