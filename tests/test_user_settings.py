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
        # And the shipped document itself validates.
        user_settings.validate('settings', files['settings']['data'])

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
                           'userCommandsRaw', 'saveUserJson', 'loadUserJson'):
            self.assertIn('id="%s"' % element_id, html, element_id)
        js = (ROOT / 'web' / 'user_settings.js').read_text()
        self.assertIn('saveUserSettings', js)
        self.assertIn('/user-settings', js)


if __name__ == '__main__':
    unittest.main()
