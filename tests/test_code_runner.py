"""Isolated runner: command validation and container flag invariants."""
import unittest
from unittest.mock import Mock, patch

import code_runner
from code_runner import command, run_command, validate_command


class CommandValidation(unittest.TestCase):
    def test_accepts_bounded_argv(self):
        self.assertEqual(validate_command(['python3', '-m', 'pytest', '-q']),
                         ['python3', '-m', 'pytest', '-q'])
        self.assertEqual(validate_command(['/usr/bin/python3', '-c', 'print(1)']),
                         ['/usr/bin/python3', '-c', 'print(1)'])

    def test_rejects_shell_strings_and_unbounded_shapes(self):
        for argv in ('rm -rf /', [], ['x'] * 17, ['python3', 'a\nb'], ['-rf'],
                     ['two words'], [42], ['python3', 'x' * 501], None):
            with self.assertRaises(ValueError, msg=str(argv)):
                validate_command(argv)

    def test_run_command_validates_before_touching_docker(self):
        with patch('code_runner._resolve_image', return_value='local/image:1'):
            with self.assertRaisesRegex(ValueError, 'single-line'):
                run_command(Mock(), ['python3', 'bad\nline'])


class ContainerFlags(unittest.TestCase):
    def entrypoint(self, argv):
        return next(item.split('=', 1)[1] for item in argv if item.startswith('--entrypoint='))

    def test_test_command_unchanged_shape(self):
        argv = command('sha256:' + 'a' * 64, '/snapshot', 'grove-test-x')
        self.assertEqual(self.entrypoint(argv), 'python3')
        self.assertIn(code_runner.WRAPPER, argv)
        for flag in ('--network=none', '--read-only', '--cap-drop=ALL', '--pull=never'):
            self.assertIn(flag, argv)

    def test_owner_command_keeps_isolation_flags(self):
        argv = command('local/image:1', '/snapshot', 'grove-command-x', ['python3', '-m', 'pytest'])
        self.assertEqual(self.entrypoint(argv), 'python3')
        self.assertEqual(argv[-2:], ['-m', 'pytest'])
        for flag in ('--network=none', '--read-only', '--cap-drop=ALL', '--pull=never',
                     '--security-opt=no-new-privileges'):
            self.assertIn(flag, argv)
        self.assertTrue(any('readonly' in item for item in argv))


class DashboardCommand(unittest.TestCase):
    def test_code_command_action_delegates_bounded_argv(self):
        from dashboard_coding import handle_coding
        workspace = Mock()
        with patch('code_runner.run_command', return_value=dict(status=0, output='ok')) as run:
            result = handle_coding(dict(action='codeCommand', session='owner', command=['echo', 'hi']),
                                   code_workspace=workspace, bot=None, preview=False)
        self.assertEqual(result['status'], 0)
        run.assert_called_once_with(workspace, ['echo', 'hi'], drafts={})

    def test_code_command_blocked_in_preview(self):
        from dashboard_coding import handle_coding
        with self.assertRaisesRegex(ValueError, 'disabled'):
            handle_coding(dict(action='codeCommand', session='owner', command=['echo', 'hi']),
                          code_workspace=Mock(), bot=None, preview=True)


if __name__ == '__main__':
    unittest.main()
