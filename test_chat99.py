from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
from assistant import Assistant
import football99, history99, calendar99, prizes99


class Chat(TestCase):
    def test_chat(self):
        with TemporaryDirectory() as d:
            app = Assistant(
                dict(
                    profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"
                ),
                Path(d) / "db",
            )
            for i, (q, expected) in enumerate(
                [
                    ("What day of the week was July 4th, 1776?", "Thursday"),
                    (
                        "How many days between February 28, 2000 and March 1, 2000?",
                        "2 days",
                    ),
                    ("Who was the 16th US president?", "Abraham Lincoln"),
                    ("Who was the US vice president on 2020-06-15?", "Mike Pence"),
                    ("Who won the 2019 FIFA Women’s World Cup?", "United States"),
                    ("Who won the 1950 World Cup?", "Uruguay"),
                    (
                        "Who won the Nobel Peace Prize in 1964?",
                        "Martin Luther King Jr.",
                    ),
                    ("When did Marie Curie win the Nobel Prize?", "1903; 1911"),
                    ("When was Marie Curie born?", "November 7, 1867"),
                ]
            ):
                with self.subTest(q=q):
                    self.assertEqual(
                        app.ask(q, str(i), "Local tools", "Default")[1].splitlines()[0],
                        expected,
                    )

    def test_boundaries(self):
        self.assertIsNone(history99.answer("Who was president of France in 1999?"))
        self.assertIn(
            "Abraham Lincoln; Andrew Johnson",
            history99.answer("Who was US president in 1865?"),
        )
        self.assertTrue(
            history99.answer("Who was US president on 1865-04-15?").startswith(
                "Andrew Johnson"
            )
        )
        self.assertIsNone(calendar99.answer("What date is 1 day after 9999-12-31?"))
        self.assertIsNone(calendar99.answer("What day was February 29, 1900?"))
        self.assertEqual(
            calendar99.answer("What date is 1 week before March 1, 2024?"), "2024-02-23"
        )
        self.assertIsNone(football99.answer("Who won the 2019 men's World Cup?"))
        self.assertIn(
            "3–3 (2–4 on penalties)",
            football99.answer(
                "What was the score of France vs Argentina at the 2022 World Cup?"
            ),
        )
        self.assertIsNone(
            prizes99.answer("Who won the Nobel Prize in Chemistry in 1800?")
        )

    def test_numbers(self):
        import numerals99

        self.assertIsNone(numerals99.answer("What is IIII in decimal?"))
        self.assertEqual(
            numerals99.answer("What is 1999 in Roman numerals?"), "MCMXCIX"
        )
        with TemporaryDirectory() as d:
            app = Assistant(dict(profiles={"Default": ""}, index=False), Path(d) / "db")
            self.assertEqual(
                app.ask(
                    "Convert 101010 from binary to hexadecimal",
                    "s",
                    "Local tools",
                    "Default",
                )[1],
                "2A",
            )
