"""Pi Zero W slim dashboard: zero_w flags and hidden blocked panels."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HIDDEN = ['bookPanel', 'internetPanel', 'prepareTraining', 'studio', 'openStudio',
          'idleGoalSettings', 'autoChatSettings', 'networkPanel', 'codeReview',
          'chatSetupPanel', 'openWriting', 'openCode', 'openApplications', 'suggestSkill']


class ZeroWFlagTests(unittest.TestCase):
    def test_activity_snapshot_reports_zero_w(self):
        import activity_view
        with TemporaryDirectory() as tmp:
            with patch('pi_zero.enabled', return_value=True):
                self.assertTrue(activity_view.snapshot(Path(tmp))['zero_w'])
            with patch('pi_zero.enabled', return_value=False):
                self.assertFalse(activity_view.snapshot(Path(tmp))['zero_w'])
            self.assertIn('zero_w', activity_view.snapshot(Path(tmp), preview=True))


class SlimStaticTests(unittest.TestCase):
    def test_css_hides_blocked_panels_and_ids_exist(self):
        css = (ROOT / 'web' / 'dashboard.css').read_text()
        self.assertIn('body.zero-w', css)
        html = (ROOT / 'dashboard.html').read_text()
        for element_id in HIDDEN:
            self.assertIn(f'#{element_id}', css, element_id)
            self.assertIn(f'id="{element_id}"', html, element_id)

    def test_status_and_js_wiring(self):
        self.assertIn("data['zero_w']", (ROOT / 'dashboard.py').read_text())
        js = (ROOT / 'web' / 'dashboard.js').read_text()
        self.assertIn('classList.toggle("zero-w"', js)
        self.assertIn('s.zero_w', js)
        activity = (ROOT / 'web' / 'activity.js').read_text()
        self.assertIn('data.zero_w', activity)
        self.assertIn('zeroW ? 30000 : 2500', activity)


if __name__ == '__main__':
    unittest.main()
