import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grove_web as gw  # noqa: E402
import web_settings as ws  # noqa: E402


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.library = Path(self.tmp.name) / 'library'
        self.library.mkdir()
        (self.library / 'manifest.json').write_text(json.dumps({'sources': []}), encoding='utf8')
        target = gw.web_dir(self.library) / 'blocklists'
        target.mkdir(parents=True)
        (target / 'unified.hosts').write_text('0.0.0.0 malware.example\n0.0.0.0 ads.example\n', encoding='utf8')
        (target / 'adult.hosts').write_text('0.0.0.0 adult.example\n', encoding='utf8')
        (target / 'ads.hosts').write_text('0.0.0.0 ads.example\n', encoding='utf8')
        (target / 'index.json').write_text(json.dumps({'lists': {'ads': {'entries': 1}}}), encoding='utf8')

    def tearDown(self):
        self.tmp.cleanup()

    def send(self, **req):
        return ws.handle(self.library, dict(action='web', session='settings', **req))

    def test_view_starts_off_with_nothing_allowed(self):
        state = ws.view(self.library)
        self.assertFalse(state['enabled'])
        self.assertFalse(state['open_browsing'])
        self.assertEqual(state['allowlist'], [])
        self.assertIn('homesteading', state['subjects'])

    def test_switches_and_stop(self):
        self.send(command='enable')
        self.send(command='open-on')
        state = self.send(command='stop')
        self.assertFalse(state['enabled'])
        self.assertFalse(state['open_browsing'])

    def test_allowlist_add_and_remove(self):
        self.assertEqual(self.send(command='allow', host='Docs.Example.org')['allowlist'], ['docs.example.org'])
        self.assertEqual(self.send(command='unallow', host='docs.example.org')['allowlist'], [])

    def test_bad_host_is_refused_before_any_change(self):
        for bad in ('', 'not a host', 'http://x.example', 'localhost'):
            with self.assertRaises(ValueError):
                self.send(command='allow', host=bad)
        self.assertEqual(ws.view(self.library)['allowlist'], [])

    def test_ads_override_and_revoke(self):
        self.assertEqual(self.send(command='allow-ads', host='ads.example')['ad_overrides'], ['ads.example'])
        self.assertEqual(self.send(command='revoke-ads', host='ads.example')['ad_overrides'], [])

    def test_schedule_refuses_listed_host_with_reason(self):
        self.send(command='allow', host='malware.example')
        with self.assertRaises(ValueError) as caught:
            self.send(command='schedule', url='http://malware.example/page', hours=24, subject='homesteading')
        self.assertIn('malware list', str(caught.exception))
        self.assertEqual(ws.view(self.library)['schedule'], [])

    def test_schedule_and_unschedule(self):
        self.send(command='allow', host='docs.example.org')
        state = self.send(command='schedule', url='http://docs.example.org/page', hours=30, subject='homesteading')
        self.assertEqual(len(state['schedule']), 1)
        self.assertEqual(self.send(command='unschedule', url='http://docs.example.org/page')['schedule'], [])

    def test_schedule_rejects_unknown_subject(self):
        with self.assertRaises(ValueError):
            self.send(command='schedule', url='http://127.0.0.1:9/', hours=24, subject='nonsense')

    def test_activity_log_is_newest_first(self):
        self.send(command='allow', host='docs.example.org')
        self.send(command='allow-ads', host='ads.example')
        log = ws.view(self.library)['log']
        self.assertEqual(log[0]['change'], 'allow-ads')
        self.assertEqual(log[1]['change'], 'allow')

    def test_unknown_command_is_refused(self):
        with self.assertRaises(ValueError):
            self.send(command='rm -rf')


if __name__ == '__main__':
    unittest.main()
