from unittest import TestCase, skipUnless
from unittest.mock import patch, Mock
from importlib.util import find_spec
from tempfile import TemporaryDirectory
from pathlib import Path
from assistant import Assistant
import natural87


class OfflineChat(TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.app = Assistant(
            dict(
                profiles={"Default": ""},
                index=False,
                models={"Test": "test.grove"},
                packs_db=Path(d.name) / "empty.db",
            ),
            Path(d.name) / "chat.db",
        )

    def ask(self, q, session="a", model="Local tools"):
        return self.app.ask(q, session, model, "Default")[1]

    def test_reference(self):
        examples = [
            ("Who wrote Pride and Prejudice?", "Jane Austen"),
            ("Who wrote 1984?", "George Orwell"),
            ("Who wrote Hamlet?", "William Shakespeare"),
            ("What is the population of France?", "68,720,337"),
            ("How big is Canada?", "9,984,670 km²"),
            ("What is photosynthesis?", "light energy"),
            ("What is the chemical symbol for gold?", "Au"),
            ("What is the atomic number of oxygen?", "number 8,"),
            ("What is the largest country in the world?", "Russia"),
            ("What continent is Peru in?", "South America"),
            ("Which country is Tokyo in?", "Japan"),
            ("Define gravity", "force"),
            ("What is Python?", "programming language"),
        ]
        for i, (q, expected) in enumerate(examples):
            with self.subTest(q=q):
                self.assertIn(expected, self.ask(q, str(i)))

    def test_calculations(self):
        self.assertEqual(self.ask("What is 15 percent of 200?"), "30")
        self.assertEqual(self.ask("What is the square root of 144?"), "12")
        self.assertEqual(self.ask("What is 2 to the power of 10?"), "1024")
        self.assertEqual(self.ask("What percent of 32 is 8?"), "25%")

    @skipUnless(find_spec("pint"), "optional Pint")
    def test_conversions(self):
        self.assertEqual(self.ask("How many feet are in a mile?"), "5280 ft")
        self.assertEqual(self.ask("What is 20 C in Fahrenheit?"), "68 degF")
        self.assertEqual(self.ask("How many ounces are in a pound?"), "16 oz")
        self.assertIsNone(natural87.route("What is 10 kilograms in seconds?"))

    def test_precedence(self):
        q = "Who wrote Hamlet?"
        self.ask("/teach " + q + " = my correction")
        self.assertEqual(self.ask(q), "my correction")
        self.assertIn("Shakespeare", self.ask(q, "b"))
        self.assertIsNone(natural87.route("/readbooks " + q))
        self.assertIsNone(
            natural87.route("Who wrote Absolutely Not A Real Title 759111?")
        )
        self.app.engine = Mock(chat=True, byte=True, context=512)
        self.app.engine.generate.side_effect = (
            lambda prompt, n: prompt + "generator response"
        )
        with patch.object(self.app, "load_engine"):
            self.assertEqual(
                self.ask("Define gravity", "c", "Test"), "generator response"
            )
