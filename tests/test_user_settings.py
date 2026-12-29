"""Owner JSON config in the settings menu: load, validate, save, conflicts.

Fixtures are copies of the shipped root JSON files in a temp folder, so
the validators run against the real documents. Run with:

    python -m unittest tests.test_user_settings -v
"""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import user_settings

ROOT = Path(__file__).resolve().parent.parent


class UserSettings(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in user_settings.FILES.values():
            shutil.copy(ROOT / name, self.root / name)

    def load(self):
        return user_settings.load_all(self.root)

    def save(self, files):
        return user_settings.save_all(self.root, files)

    def test_loads_shipped_files_with_revisions(self):
        files = self.load()
        self.assertEqual(set(files), {'settings', 'improvement', 'commands'})
        # The shipped defaults this feature promises: web on, planner on.
        self.assertTrue(files['settings']['data']['internet']['enabled'])
        self.assertTrue(files['improvement']['data']['autonomous_planner'])
        for name, entry in files.items():
            raw = (self.root / user_settings.FILES[name]).read_bytes()
            self.assertEqual(entry['revision'], hashlib.sha256(raw).hexdigest())

    def test_roundtrip_preserves_unknown_keys_and_writes_pretty_json(self):
        files = self.load()
        files['settings']['data']['custom_owner_key'] = {'nested': [1, 2]}
        files['settings']['data']['internet']['enabled'] = False
        saved = self.save(files)
        self.assertEqual(saved['settings']['data']['custom_owner_key'], {'nested': [1, 2]})
        self.assertFalse(saved['settings']['data']['internet']['enabled'])
        text = (self.root / 'settings.json').read_text()
        self.assertEqual(json.loads(text)['custom_owner_key'], {'nested': [1, 2]})
        self.assertTrue(text.endswith('\n'))

    def test_stale_revision_conflicts_and_writes_nothing(self):
        files = self.load()
        files['settings']['data']['speaker'] = True
        # Simulate another tab saving settings.json first.
        other = self.load()
        other['settings']['data']['speaker'] = False
        other['commands']['data']['time'] = ['what time is it']
        self.save(other)
        before = {name: (self.root / user_settings.FILES[name]).read_bytes()
                  for name in user_settings.FILES}
        with self.assertRaises(user_settings.SettingsConflict):
            self.save(files)
        after = {name: (self.root / user_settings.FILES[name]).read_bytes()
                 for name in user_settings.FILES}
        self.assertEqual(before, after, 'a conflicted save writes no file at all')

    def test_missing_file_loads_empty_and_saves(self):
        (self.root / 'commands.json').unlink()
        files = self.load()
        self.assertEqual(files['commands']['data'], {})
        files['commands']['data']['time'] = ['what time is it']
        saved = self.save(files)
        self.assertEqual(saved['commands']['data'], {'time': ['what time is it']})

    def test_invalid_json_is_reported_not_guessed(self):
        (self.root / 'settings.json').write_text('{broken')
        with self.assertRaisesRegex(ValueError, 'not valid JSON'):
            self.load()

    def test_symlink_is_refused(self):
        target = self.root / 'elsewhere.json'
        target.write_text('{}')
        (self.root / 'commands.json').unlink()
        try:
            os.symlink(target, self.root / 'commands.json')
        except (OSError, NotImplementedError):
            self.skipTest('symlinks unavailable')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            self.load()

    def test_settings_validation(self):
        files = self.load()
        def broken(mutate):
            import copy
            data = copy.deepcopy(files['settings']['data'])
            mutate(data)
            with self.assertRaises(ValueError):
                user_settings.validate('settings', data)
        broken(lambda d: d.update(speaker='yes'))
        broken(lambda d: d.update(internet={'enabled': 'true'}))
        broken(lambda d: d.update(internet={'search': {'provider': 'altavista'}}))
        broken(lambda d: d.update(ollama_context=True))
        broken(lambda d: d.update(ollama_context=1))
        broken(lambda d: d.update(led_pin='13'))
        broken(lambda d: d.update(profiles={'x': 3}))
        broken(lambda d: d.update(voice_service={'volume': 'loud'}))
        broken(lambda d: d.update(coordinator_machine=42))
        broken(lambda d: d.update(coordinator_machine=''))
        broken(lambda d: d.update(data_root=42))
        # And the shipped document itself validates.
        user_settings.validate('settings', files['settings']['data'])
        designated = dict(files['settings']['data'])
        designated['coordinator_machine'] = 'pi-1'
        user_settings.validate('settings', designated)

    def test_improvement_uses_canonical_plan_validator(self):
        files = self.load()
        plan = files['improvement']['data']
        user_settings.validate('improvement', plan)
        for mutate in (lambda p: p.update(max_attempts=9),
                       lambda p: p.update(benchmark_repetitions=7),
                       lambda p: p.update(tasks=[]),
                       lambda p: p.update(evidence_workflow='yes'),
                       lambda p: p.update(proposal_pr={'enabled': True})):
            import copy
            candidate = copy.deepcopy(plan)
            mutate(candidate)
            with self.assertRaises(ValueError):
                user_settings.validate('improvement', candidate)

    def test_commands_validation(self):
        user_settings.validate('commands', {'time': ['what time is it']})
        with self.assertRaises(ValueError):
            user_settings.validate('commands', {'time': 'what time is it'})
        with self.assertRaises(ValueError):
            user_settings.validate('commands', {'time': [3]})

    def test_environment_validation(self):
        good = {'GROVE_PROJECT_ROOT': '/work', 'GROVE_HTTP_SLOTS': 8,
                'GROVE_FETCH_MIN_INTERVAL': '0.5', 'GROVE_BROWSER_NO_SANDBOX': True,
                'GROVE_SPEECH_CACHE': '0', 'GROVE_ALLOWED_HOSTS': 'pi.local, 192.168.1.5'}
        clean = user_settings.validate_environment(good)
        self.assertEqual(clean['GROVE_PROJECT_ROOT'], '/work')
        self.assertEqual(clean['GROVE_HTTP_SLOTS'], '8')
        self.assertEqual(clean['GROVE_FETCH_MIN_INTERVAL'], '0.5')
        self.assertEqual(clean['GROVE_BROWSER_NO_SANDBOX'], '1')
        self.assertEqual(clean['GROVE_SPEECH_CACHE'], '0')
        # On/off spellings the readers historically accepted normalize too.
        self.assertEqual(user_settings.validate_environment(
            {'GROVE_BROWSER_NO_SANDBOX': 'yes', 'GROVE_IDLE_AUTONOMY': 'off'}),
            {'GROVE_BROWSER_NO_SANDBOX': '1', 'GROVE_IDLE_AUTONOMY': '0'})
        self.assertEqual(user_settings.validate_environment(None), {})
        self.assertEqual(user_settings.validate_environment(
            {'GROVE_BIND_HOST': '  ', 'GROVE_ZIM': None}), {})
        for bad in ({'GROVE_NOPE': 'x'}, {'GROVE_HTTP_SLOTS': 0},
                    {'GROVE_HTTP_SLOTS': 'eight'}, {'GROVE_HTTP_SLOTS': True},
                    {'GROVE_ALLOWED_HOSTS': '*.local'},
                    {'GROVE_ALLOWED_HOSTS': 'https://pi.local'},
                    {'GROVE_BROWSER_NO_SANDBOX': 'maybe'},
                    {'GROVE_FETCH_MIN_INTERVAL': 9},
                    {'GROVE_PROJECT_ROOT': 42}):
            with self.assertRaises(ValueError, msg=str(bad)):
                user_settings.validate_environment(bad)
        with self.assertRaises(ValueError):
            user_settings.validate_environment(['GROVE_HTTP_SLOTS'])

    def test_environment_rejected_by_settings_validation(self):
        files = self.load()
        data = dict(files['settings']['data'])
        data['environment'] = {'GROVE_HTTP_SLOTS': 999}
        with self.assertRaises(ValueError):
            user_settings.validate('settings', data)

    def test_environment_roundtrip_and_invalid_save_writes_nothing(self):
        files = self.load()
        files['settings']['data']['environment'] = {
            'GROVE_PROJECT_ROOT': '/work', 'GROVE_HTTP_SLOTS': 4}
        saved = self.save(files)
        self.assertEqual(saved['settings']['data']['environment'],
                         {'GROVE_PROJECT_ROOT': '/work', 'GROVE_HTTP_SLOTS': 4})
        before = (self.root / 'settings.json').read_bytes()
        files2 = self.load()
        files2['settings']['data']['environment'] = {'GROVE_HTTP_SLOTS': 999}
        with self.assertRaises(ValueError):
            self.save(files2)
        self.assertEqual((self.root / 'settings.json').read_bytes(), before)

    def test_apply_environment_overrides_launch_env_and_restores(self):
        user_settings._reset_launch_snapshot()
        self.addCleanup(user_settings._reset_launch_snapshot)
        with patch.dict(os.environ, {'GROVE_HTTP_SLOTS': '3'}, clear=True):
            applied, error = user_settings.apply_environment(
                {'GROVE_HTTP_SLOTS': 5, 'GROVE_BIND_HOST': '0.0.0.0'})
            self.assertIsNone(error)
            self.assertEqual(applied, {'GROVE_HTTP_SLOTS': '5', 'GROVE_BIND_HOST': '0.0.0.0'})
            self.assertEqual(os.environ['GROVE_HTTP_SLOTS'], '5')
            applied, error = user_settings.apply_environment({})
            self.assertIsNone(error)
            self.assertEqual(os.environ['GROVE_HTTP_SLOTS'], '3')
            self.assertNotIn('GROVE_BIND_HOST', os.environ)

    def test_apply_environment_invalid_leaves_env_untouched(self):
        user_settings._reset_launch_snapshot()
        self.addCleanup(user_settings._reset_launch_snapshot)
        with patch.dict(os.environ, {'GROVE_HTTP_SLOTS': '3'}, clear=True):
            applied, error = user_settings.apply_environment({'GROVE_HTTP_SLOTS': 999})
            self.assertEqual(applied, {})
            self.assertTrue(error)
            self.assertEqual(os.environ['GROVE_HTTP_SLOTS'], '3')

    def test_unknown_file_rejected(self):
        with self.assertRaises(ValueError):
            user_settings.validate('secrets', {})
        files = self.load()
        files['secrets'] = {'data': {}, 'revision': 'x'}
        with self.assertRaises(ValueError):
            self.save(files)


class DashboardWiring(unittest.TestCase):
    def test_save_action_passes_request_validation(self):
        from request_validation import validate_request
        req = validate_request(
            {'action': 'saveUserSettings', 'session': 'owner',
             'settings': {'files': {'settings': {'data': {}, 'revision': 'x'}}}},
            {'models': {}, 'profiles': {}})
        self.assertEqual(req['action'], 'saveUserSettings')
        with self.assertRaises(ValueError):
            validate_request({'action': 'saveUserSettings', 'session': 'owner'},
                             {'models': {}, 'profiles': {}})

    def test_dashboard_source_dispatches_and_loads(self):
        source = (ROOT / 'dashboard.py').read_text()
        self.assertIn("'/user-settings'", source)
        self.assertIn("action == 'saveUserSettings'", source)
        self.assertIn('user_settings.load_all', source)
        self.assertIn('user_settings.save_all', source)

    def test_settings_menu_assets_are_registered(self):
        assets = (ROOT / 'dashboard_assets.py').read_text()
        self.assertIn("'user_settings'", assets)
        html = (ROOT / 'dashboard.html').read_text()
        self.assertIn('/assets/user_settings.js', html)
        for element_id in ('userInternetEnabled', 'userAutonomyPlanner',
                           'userSettingsRaw', 'userImprovementRaw',
                           'userCommandsRaw', 'saveUserJson', 'loadUserJson',
                           'mainMachineSelect', 'mainMachineStatus', 'userDataRoot'):
            self.assertIn('id="%s"' % element_id, html, element_id)
        js = (ROOT / 'web' / 'user_settings.js').read_text()
        self.assertIn('coordinator_machine', js)
        self.assertIn('data_root', js)
        self.assertIn('mainMachineSelect', js)
        self.assertIn('saveUserSettings', js)
        self.assertIn('/user-settings', js)


    def test_app_settings_are_wired_end_to_end(self):
        source = (ROOT / 'dashboard.py').read_text()
        self.assertIn('user_settings.apply_environment', source)
        self.assertIn('user_settings.validate_environment', source)
        html = (ROOT / 'dashboard.html').read_text()
        js = (ROOT / 'web' / 'user_settings.js').read_text()
        # Every registered App setting has a labelled field and a JS mapping,
        # so the panel cannot silently drift from the registry.
        for key in user_settings.ENVIRONMENT_SETTINGS:
            self.assertIn(key, html, key)
            self.assertIn(key, js, key)


    def test_enrolled_machines_lists_this_machine_and_inventory(self):
        import dashboard
        with tempfile.TemporaryDirectory() as folder:
            machines = dashboard.enrolled_machines(
                {'cluster_inventory': str(Path(folder) / 'missing.json')})
            self.assertEqual([m['id'] for m in machines], ['__this__'])
            inventory = Path(folder) / 'cluster.json'
            inventory.write_text(json.dumps({'workers': [
                {'id': 'pi-1', 'url': 'https://pi-1.local:8091',
                 'token_env': 'GROVE_WORKER_TOKEN_PI1'},
                {'id': 'gpu-box', 'url': 'https://gpu-box.local:8091',
                 'token_env': 'GROVE_WORKER_TOKEN_GPU'}]}))
            machines = dashboard.enrolled_machines({'cluster_inventory': str(inventory)})
            self.assertEqual([m['id'] for m in machines], ['__this__', 'pi-1', 'gpu-box'])
            self.assertEqual(machines[1]['host'], 'pi-1.local')
            self.assertTrue(machines[0]['this'])
            self.assertFalse(machines[1]['this'])


    def test_resolve_data_root_precedence(self):
        import dashboard
        home = Path(dashboard.__file__).resolve().parent
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(dashboard.resolve_data_root({}), Path('grove-data'))
            self.assertEqual(dashboard.resolve_data_root({'data_root': '  '}), Path('grove-data'))
            self.assertEqual(dashboard.resolve_data_root({'data_root': '/mnt/grove-data'}), Path('/mnt/grove-data'))
            self.assertEqual(dashboard.resolve_data_root({'data_root': 'rel-data'}), home / 'rel-data')
        with patch.dict(os.environ, {'GROVE_DATA_ROOT': '/srv/grove'}, clear=True):
            self.assertEqual(dashboard.resolve_data_root({}), Path('/srv/grove'))
            self.assertEqual(dashboard.resolve_data_root({'data_root': '/mnt/grove-data'}), Path('/mnt/grove-data'))

    def test_assistant_db_path_prefers_existing_locations(self):
        import dashboard
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            data = base / 'data'
            data.mkdir()
            try:
                os.chdir(base)
                self.assertEqual(dashboard.assistant_db_path(data), str(data / 'assistant.db'))
                (base / 'assistant.db').touch()
                self.assertEqual(dashboard.assistant_db_path(data), 'assistant.db')
                (data / 'assistant.db').touch()
                self.assertEqual(dashboard.assistant_db_path(data), str(data / 'assistant.db'))
            finally:
                os.chdir(previous)

    def test_data_root_path_reads_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(user_settings.data_root_path(root), root / 'grove-data')
            (root / 'settings.json').write_text(json.dumps({'data_root': '/mnt/grove-data'}))
            self.assertEqual(user_settings.data_root_path(root), Path('/mnt/grove-data'))
            (root / 'settings.json').write_text(json.dumps({'data_root': 'rel'}))
            self.assertEqual(user_settings.data_root_path(root), root / 'rel')
            (root / 'settings.json').write_text(json.dumps({'data_root': 42}))
            with patch.dict(os.environ, {'GROVE_DATA_ROOT': '/srv/grove'}, clear=True):
                self.assertEqual(user_settings.data_root_path(root), Path('/srv/grove'))
    def test_data_file_defaults_new_install_uses_data_root(self):
        import dashboard
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            data = base / 'store'
            try:
                os.chdir(base)
                cfg = dashboard.data_file_defaults({}, data)
                self.assertEqual(cfg['index'], str(data / 'knowledge.db'))
                self.assertEqual(cfg['packs_db'], str(data / 'packs.db'))
            finally:
                os.chdir(previous)

    def test_data_file_defaults_legacy_files_keep_winning(self):
        import dashboard
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            data = base / 'store'
            try:
                os.chdir(base)
                (base / 'knowledge.db').touch()
                (base / 'packs.db').touch()
                cfg = dashboard.data_file_defaults({}, data)
                self.assertEqual(cfg['index'], 'knowledge.db')
                self.assertEqual(cfg['packs_db'], 'packs.db')
            finally:
                os.chdir(previous)

    def test_data_file_defaults_respect_explicit_values(self):
        import dashboard
        cfg = dashboard.data_file_defaults({'index': '/elsewhere/k.db', 'packs_db': False}, Path('/store'))
        self.assertEqual(cfg['index'], '/elsewhere/k.db')
        self.assertIs(cfg['packs_db'], False)
        preview = dashboard.data_file_defaults({'index': False, 'packs_db': 'preview-packs.db'}, Path('preview-data'))
        self.assertIs(preview['index'], False)
        self.assertEqual(preview['packs_db'], 'preview-packs.db')



if __name__ == '__main__':
    unittest.main()
