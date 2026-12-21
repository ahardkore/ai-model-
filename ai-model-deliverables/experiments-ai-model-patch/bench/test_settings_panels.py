from unittest import mock
import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, '/tmp/ai-model-/experiments/ai-model-patch/bench')
import settings_panels as sp

class PanelTests(unittest.TestCase):
    def test_voice_reports_device_settings_only(self):
        v = sp.voice({'speaker': True, 'voice_service': {'voice': 'en-us', 'speed': 150, 'volume': 90, 'wake': 'hey grove'}})
        self.assertTrue(v['speaker']); self.assertEqual(v['device_voice'], 'en-us'); self.assertEqual(v['speed'], 150)
        self.assertIn('voice-00', v['note'])

    def test_training_status_from_log_tail(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'training.log'
            self.assertFalse(sp.training(p)['log'])
            p.write_text('step 1\nstep 200 loss 1.9\n')
            self.assertEqual(sp.training(p)['status'], 'step 200 loss 1.9')

    def test_library_groups_duplicate_splits(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = {'split_rule': 'by source', 'totals': {'sources': 2}, 'sources': [
                dict(id='a', title='A book', subject='history', license='PD', split='train', characters=10),
                dict(id='a', title='A book', subject='history', license='PD', split='val', characters=10),
                dict(id='b', title='B book', subject='medicine', license='PD', split='train', characters=5)]}
            (Path(d) / 'manifest.json').write_text(json.dumps(manifest))
            lib = sp.library(d)
            self.assertEqual([s['id'] for s in lib['sources']], ['a', 'b'])
            self.assertEqual(lib['sources'][0]['splits'], ['train', 'val'])
            self.assertEqual(lib['totals'], {'sources': 2})

    def test_missing_library(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(sp.library(d)['installed'])

    def test_overview_shape(self):
        out = sp.overview({}, training_log=Path('/nonexistent'), library_folder='/nonexistent')
        self.assertEqual(set(out), {'voice', 'training', 'training_defaults', 'styles', 'library'})

if __name__ == '__main__':
    unittest.main()


import os as _os  # noqa: E402
import sys as _sys  # noqa: E402
import subprocess  # noqa: E402
import tempfile as _tf  # noqa: E402


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = _tf.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / 'settings.json'
        self.path.write_text(json.dumps({'speaker': True, 'knowledge': {'a': 'b'},
                                         'voice_service': {'voice': 'en-us', 'wake': 'hey grove', 'speed': 160, 'volume': 100}}),
                             encoding='utf8')
        self.cwd = _os.getcwd(); _os.chdir(self.dir)
        self.cfg = json.loads(self.path.read_text(encoding='utf8'))
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(sp, 'restart_voice', return_value='stubbed').start()

    def tearDown(self):
        _os.chdir(self.cwd); self.tmp.cleanup()

    def test_voice_saves_and_keeps_other_keys(self):
        sp.handle(self.cfg, self.path, dict(command='save-voice', voice='en-gb', speed=140, volume=120),
                  choices=['en-us', 'en-gb'])
        saved = json.loads(self.path.read_text(encoding='utf8'))
        self.assertEqual(saved['voice_service'], {'voice': 'en-gb', 'wake': 'hey grove', 'speed': 140, 'volume': 120})
        self.assertEqual(saved['knowledge'], {'a': 'b'})
        self.assertEqual(self.cfg['voice_service']['voice'], 'en-gb')  # running config updated in place

    def test_voice_outside_choices_is_refused_and_nothing_written(self):
        before = self.path.read_text(encoding='utf8')
        with self.assertRaises(ValueError):
            sp.handle(self.cfg, self.path, dict(command='save-voice', voice='../../etc', speed=140, volume=100),
                      choices=['en-us'])
        self.assertEqual(self.path.read_text(encoding='utf8'), before)

    def test_speed_and_volume_limits(self):
        for speed, volume in ((79, 100), (301, 100), (160, -1), (160, 201)):
            with self.assertRaises(ValueError):
                sp.handle(self.cfg, self.path, dict(command='save-voice', voice='en-us', speed=speed, volume=volume),
                          choices=['en-us'])

    def test_training_saves_valid_values(self):
        out = sp.handle(self.cfg, self.path, dict(command='save-training', steps=500, width=96, heads=6, layers=2,
                                                  context=128, rope='false', rate='0.001'))
        self.assertEqual(out['training_defaults']['steps'], 500)
        self.assertFalse(out['training_defaults']['rope'])
        self.assertEqual(json.loads(self.path.read_text(encoding='utf8'))['training_defaults']['width'], 96)

    def test_training_rejects_bad_combinations(self):
        cases = [
            dict(steps=10, width=100, heads=8, layers=1, context=16, rope=True, rate=0.001),   # 100 % 8 != 0
            dict(steps=10, width=24, heads=8, layers=1, context=16, rope=True, rate=0.001),    # head size 3, odd with rope
            dict(steps=5000, width=64, heads=8, layers=1, context=16, rope=True, rate=0.001),  # steps too high
            dict(steps=10, width=64, heads=8, layers=1, context=16, rope=True, rate=0),        # rate not positive
            dict(steps=10, width=64, heads=8, layers=1, context=16, rope=True, rate='fast'),   # rate not a number
        ]
        for values in cases:
            with self.assertRaises(ValueError, msg=str(values)):
                sp.handle(self.cfg, self.path, dict(command='save-training', **values))
        self.assertNotIn('training_defaults', json.loads(self.path.read_text(encoding='utf8')))

    def test_unknown_command_refused(self):
        with self.assertRaises(ValueError):
            sp.handle(self.cfg, self.path, dict(command='format-disk'))

    def test_styles_list_profiles_with_descriptions(self):
        cfg = dict(profiles={'Default': '', 'Friendly': 'Answer warmly.'})
        self.assertEqual(sp.styles(cfg), [dict(name='Default', description='Standard answers.'),
                                          dict(name='Friendly', description='Answer warmly.')])

    def test_preset_styles_are_valid_profiles(self):
        for name, text in sp.PRESET_STYLES.items():
            self.assertTrue(name and text.strip())


class RestartTests(unittest.TestCase):
    def fake(self, active_output, restart_code=0, restart_error=''):
        calls = []
        def runner(args, **kwargs):
            calls.append(args)
            if args[1:3] == ['--user', 'is-active']:
                return subprocess.CompletedProcess(args, 0, stdout=active_output + '\n', stderr='')
            return subprocess.CompletedProcess(args, restart_code, stdout='', stderr=restart_error)
        return runner, calls

    def test_running_service_is_restarted(self):
        runner, calls = self.fake('active')
        notice = sp.restart_voice(runner)
        self.assertEqual(calls[-1], ['systemctl', '--user', 'restart', 'grove-voice.service'])
        self.assertIn('restarted', notice)

    def test_stopped_or_disabled_service_is_never_started(self):
        for state in ('inactive', 'failed', 'unknown'):
            runner, calls = self.fake(state)
            notice = sp.restart_voice(runner)
            self.assertFalse(any('restart' in call for call in calls), state)
            self.assertIn('not running', notice)

    def test_failed_restart_is_reported(self):
        runner, _ = self.fake('active', restart_code=1, restart_error='Failed to restart grove-voice.service')
        self.assertIn('did not restart', sp.restart_voice(runner))

    def test_no_user_service_manager_is_reported(self):
        def runner(args, **kwargs):
            raise FileNotFoundError('systemctl')
        self.assertIn('no user service manager', sp.restart_voice(runner))

    def test_voice_save_reports_notice_and_training_save_does_not(self):
        import tempfile as tf
        with tf.TemporaryDirectory() as d:
            path = Path(d) / 'settings.json'
            path.write_text('{}')
            cfg = {}
            runner, calls = self.fake('inactive')
            out = sp.handle(cfg, path, dict(command='save-voice', voice='en-us', speed=160, volume=100),
                            choices=['en-us'], runner=runner)
            self.assertIn('notice', out)
            out = sp.handle(cfg, path, dict(command='save-training', steps=10, width=64, heads=8, layers=1,
                                            context=16, rope=True, rate=0.001), runner=runner)
            self.assertNotIn('notice', out)
