"""Terminal presentation and local controls without model downloads or a TTY."""
from io import StringIO
import os
import unittest
from unittest.mock import Mock, patch

from console_ui import Console, safe_text


class Terminal(StringIO):
    def isatty(self):
        return True


class ConsoleUI(unittest.TestCase):
    def bot(self):
        return Mock(cfg={'models': {'Small model': 'small.grove'},
                         'profiles': {'Default': '', 'Brief': 'Be brief'}},
                    loaded=None, ask=Mock(return_value=('Tools', 'An answer.')))

    def test_pipe_is_quiet_and_blank_lines_do_not_generate(self):
        bot = self.bot(); output = StringIO()
        Console(bot, source=StringIO('\nHello\n/exit\nignored\n'), output=output).run()
        self.assertEqual(output.getvalue(), 'Tools An answer.\n')
        bot.ask.assert_called_once_with('Hello', 'terminal', 'Local tools', 'Default')
        bot.release_engine.assert_called_once()

    def test_switches_and_lists_do_not_reach_model(self):
        bot = self.bot(); output = StringIO()
        Console(bot, source=StringIO('/help\n/models\n/profiles\n/model Small model\n/profile Brief\n/session school work\n/status\nHi\n/quit\n'), output=output).run()
        bot.ask.assert_called_once_with('Hi', 'school work', 'Small model', 'Brief')
        self.assertIn('* Local tools', output.getvalue())
        self.assertIn('Console commands', output.getvalue())
        self.assertIn('Local model loaded: none', output.getvalue())
        self.assertEqual(bot.release_engine.call_count, 2)

    def test_bad_selection_is_recoverable_and_preserves_state(self):
        bot = self.bot(); output = StringIO()
        Console(bot, source=StringIO('/model missing\n/profile missing\n/session\nHello\n'), output=output).run()
        self.assertEqual(output.getvalue().count('Error:'), 3)
        bot.ask.assert_called_once_with('Hello', 'terminal', 'Local tools', 'Default')

    def test_answer_error_does_not_end_conversation(self):
        bot = self.bot(); bot.ask.side_effect = [ValueError('Try again'), ('Tools', 'OK')]
        output = StringIO()
        Console(bot, source=StringIO('First\nSecond\n'), output=output).run()
        self.assertEqual(output.getvalue(), 'Error: Try again\nTools OK\n')

    def test_terminal_banner_prompt_and_plain_override(self):
        for plain in (False, True):
            with self.subTest(plain=plain), patch.dict(os.environ, {'TERM': 'xterm', 'NO_COLOR': ''}):
                output = Terminal(); bot = self.bot()
                Console(bot, source=Terminal('Hello\n/exit\n'), output=output, plain=plain).run()
                text = output.getvalue()
                self.assertIn('You > ', text)
                self.assertNotIn('\x1b', text)
                self.assertEqual('GROVE / offline assistant' in text, not plain)
                self.assertEqual('Grove / Tools /' in text, not plain)

    def test_terminal_controls_from_model_or_labels_are_not_executed(self):
        self.assertEqual(safe_text('\x1b[2Jhello\x1b]0;bad title\x07\n\tworld\x00\x9b'), 'hello\n\tworld')
        bot = self.bot(); bot.ask.return_value = ('Tools\x1b[31m', 'Keep\x1b[2Jthis')
        output = StringIO()
        Console(bot, source=StringIO('hello\n'), output=output).run()
        self.assertEqual(output.getvalue(), 'Tools Keepthis\n')

    def test_release_is_explicit_and_preserves_session(self):
        bot = self.bot(); output = StringIO()
        with patch('devices.release_speech_model') as release:
            Console(bot, session='private', source=StringIO('/release\nHi\n'), output=output).run()
        release.assert_called_once()
        bot.ask.assert_called_once_with('Hi', 'private', 'Local tools', 'Default')
        self.assertIn('history are unchanged', output.getvalue())

    def test_interrupt_and_unexpected_failure_release_worker(self):
        for error in (KeyboardInterrupt(), RuntimeError('failure')):
            with self.subTest(error=type(error).__name__):
                bot = self.bot(); bot.ask.side_effect = error
                ui = Console(bot, source=StringIO('Hello\n'), output=StringIO())
                if isinstance(error, RuntimeError):
                    with self.assertRaises(RuntimeError):
                        ui.run()
                else:
                    ui.run()
                bot.release_engine.assert_called_once()


if __name__ == '__main__':
    unittest.main()
