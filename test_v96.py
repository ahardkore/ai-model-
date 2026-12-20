from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from assistant import Assistant
import choice96, books


class AnswerFirst(TestCase):
    def test_unique(self):
        row = ("Book", 1, 2, "p", "The planet Mars is red.")
        hit = ("Mars", row[-1], row)
        old = (0, None, None)
        for opts in [["Mars", "the Mars"], ["Venus", "Mercury"]]:
            self.assertIs(choice96.resolve(hit, opts, old), old)
        self.assertEqual(
            choice96.resolve(hit, ["Mercury", "MARS."], old), (1, row, row[-1])
        )
        self.assertIs(choice96.resolve(("2.5", "2.5", row), ["25", "2"], old), old)

    def test_chat(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "chat.db"
            file = Path(d) / "Planets.txt"
            file.write_text("Mars is the red planet.")
            books.learn(path, "s", file)
            app = Assistant(dict(profiles={"Default": ""}, index=False), path)

            def ask(cmd):
                return app.ask(
                    cmd + " Which planet is red? | Venus | Mars",
                    "s",
                    "Local tools",
                    "Default",
                )[1]

            previous = ask("/bookchoice83")
            self.assertEqual(ask("/bookchoice"), previous)
            with patch("library93.indexed", return_value=True), patch(
                "choice96.pair", side_effect=ImportError
            ):
                self.assertEqual(ask("/bookchoice"), previous)
            with patch("library93.indexed", return_value=True), patch(
                "rank93.ranked", return_value=[]
            ), patch("mobile20.load"), patch(
                "spans94.candidates",
                return_value=(
                    (
                        "Mars",
                        file.read_text(),
                        ("Planets.txt", 1, 1, "text", file.read_text()),
                    ),
                    [],
                    None,
                ),
            ):
                result = ask("/bookchoice")
                self.assertIn("Reader match", result)
                self.assertIn("choice 2: Mars", result)
