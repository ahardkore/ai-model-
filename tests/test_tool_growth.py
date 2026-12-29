"""Governed self-built tools: validation, evidence promotion, owner revoke."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import tool_growth
from tool_growth import register, record_use, revoke, snapshot, validate_source


GOOD = 'def clamp(value, low, high):\n    return max(low, min(high, value))\n'


class ToolGrowth(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'experiments'

    def test_register_proposed_tool_without_exposing_source(self):
        tool = register(self.root, 'clamp', 'Clamp a number into a range.', GOOD,
                        experiment_id='2026-12-22-abcdef012345')
        self.assertEqual(tool['status'], 'proposed')
        self.assertEqual(tool['source_chars'], len(GOOD))
        self.assertNotIn('source', tool)
        self.assertEqual(snapshot(self.root)['proposed'], 1)

    def test_register_rejects_unsafe_or_unbounded_source(self):
        cases = [
            ('bad name!', GOOD),
            ('ok_name', ''),
            ('ok_name', 'x = 1\n'),
            ('ok_name', 'def f():\n    return subprocess.run(["ls"])\n'),
            ('ok_name', 'def f():\n    return eval("1+1")\n'),
            ('ok_name', 'def broken(:\n'),
            ('ok_name', 'def f():\n    return ' + 'x' * 20000 + '\n'),
        ]
        for name, source in cases:
            with self.assertRaises(ValueError, msg=(name, source[:30])):
                register(self.root, name, 'A helper.', source)
        self.assertEqual(snapshot(self.root)['tools'], [])

    def test_source_must_define_a_function(self):
        with self.assertRaisesRegex(ValueError, 'function'):
            validate_source('VALUE = 42\n')
        self.assertEqual(validate_source(GOOD), GOOD)

    def test_conflicting_source_for_existing_name_refused(self):
        register(self.root, 'clamp', 'Clamp a number.', GOOD)
        again = register(self.root, 'clamp', 'Clamp a number.', GOOD)
        self.assertEqual(again['name'], 'clamp')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            register(self.root, 'clamp', 'Different.', 'def other():\n    return 1\n')

    def test_promotion_needs_two_distinct_successful_days(self):
        register(self.root, 'clamp', 'Clamp a number.', GOOD, experiment_id='2026-12-22-aaaaaaaaaaaa')
        record_use(self.root, 'clamp', '2026-12-22-aaaaaaaaaaaa', 'success')
        self.assertEqual(snapshot(self.root)['active'], 0)
        record_use(self.root, 'clamp', '2026-12-22-bbbbbbbbbbbb', 'success')
        self.assertEqual(snapshot(self.root)['active'], 0)
        record_use(self.root, 'clamp', '2026-12-23-cccccccccccc', 'success')
        self.assertEqual(snapshot(self.root)['active'], 1)

    def test_failures_do_not_promote_and_duplicates_count_once(self):
        register(self.root, 'clamp', 'Clamp a number.', GOOD)
        record_use(self.root, 'clamp', '2026-12-22-aaaaaaaaaaaa', 'failure')
        record_use(self.root, 'clamp', '2026-12-22-aaaaaaaaaaaa', 'success')
        record_use(self.root, 'clamp', '2026-12-23-bbbbbbbbbbbb', 'failure')
        tool = snapshot(self.root)['tools'][0]
        self.assertEqual(tool['uses'], 2)
        self.assertEqual(tool['successful_days'], 0)
        self.assertEqual(tool['status'], 'proposed')

    def test_guidance_lists_only_active_tools(self):
        register(self.root, 'clamp', 'Clamp a number into a range.', GOOD)
        self.assertEqual(tool_growth.guidance(self.root), '')
        record_use(self.root, 'clamp', '2026-12-22-aaaaaaaaaaaa', 'success')
        record_use(self.root, 'clamp', '2026-12-23-bbbbbbbbbbbb', 'success')
        text = tool_growth.guidance(self.root)
        self.assertIn('clamp', text)
        self.assertIn('isolated test runner', text)
        self.assertLessEqual(len(text), 400)

    def test_revoke_disables_and_locks_out(self):
        register(self.root, 'clamp', 'Clamp a number.', GOOD)
        revoked = revoke(self.root, 'clamp')
        self.assertEqual(revoked['status'], 'disabled')
        record_use(self.root, 'clamp', '2026-12-22-aaaaaaaaaaaa', 'success')
        record_use(self.root, 'clamp', '2026-12-23-bbbbbbbbbbbb', 'success')
        self.assertEqual(snapshot(self.root)['tools'][0]['status'], 'disabled')
        with self.assertRaises(ValueError):
            revoke(self.root, 'missing_tool')

    def test_day_mismatch_between_experiment_and_day_refused(self):
        register(self.root, 'clamp', 'Clamp a number.', GOOD)
        with self.assertRaisesRegex(ValueError, 'does not match'):
            record_use(self.root, 'clamp', '2026-12-22-aaaaaaaaaaaa', 'success', day='2026-12-23')


class ToolDashboard(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'experiments'

    def test_tool_info_and_revoke_actions(self):
        from dashboard_skills import handle_skills
        register(self.root, 'clamp', 'Clamp a number.', GOOD)
        info = handle_skills(dict(action='toolInfo'), self.root, None)
        self.assertEqual(info['proposed'], 1)
        result = handle_skills(dict(action='toolRevoke', tool='clamp'), self.root, None)
        self.assertEqual(result['tool']['status'], 'disabled')
        with self.assertRaisesRegex(ValueError, 'local-only'):
            handle_skills(dict(action='toolInfo'), self.root, None, preview=True)


if __name__ == '__main__':
    unittest.main()
