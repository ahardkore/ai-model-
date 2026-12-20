from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from assistant import Assistant
import compare_facts99 as facts


class Comparisons(TestCase):
    def test_ordinary_chat(self):
        examples = [
            ("What is the tallest mountain in the world?", "Mount Everest"),
            ("What is the second highest mountain on Earth?", "K2:"),
            ("What is the largest planet in our solar system?", "Jupiter"),
            ("Which planet is nearest to the Sun?", "Mercury"),
            ("What is the hottest planet?", "Venus"),
            ("Which is larger, India or Australia?", "Australia"),
            ("Which country has more people, India or China?", "India"),
            (
                "What is the capital of the largest country in South America?",
                "Brasília",
            ),
            (
                "What is the capital of the second largest country in Africa?",
                "Kinshasa",
            ),
            ("How many planets are in the solar system?", "8 planets"),
        ]
        with TemporaryDirectory() as d:
            app = Assistant(dict(profiles={"Default": ""}, index=False), Path(d) / "db")
            for i, (q, a) in enumerate(examples):
                with self.subTest(q=q):
                    self.assertTrue(
                        app.ask(q, str(i), "Local tools", "Default")[1].startswith(a)
                    )

    def test_dimensions(self):
        for q in [
            "Is Earth larger than Canada?",
            "Is Mercury hotter than France?",
            "What is the tallest country?",
            "What is the largest planet in the galaxy?",
            "What is the ninth largest planet?",
            "What is the capital of the largest planet?",
            "/sources Which is hotter Mars or Jupiter?",
        ]:
            self.assertIsNone(facts.route(q), q)

    def test_reversal(self):
        for left, right in [
            ("France", "Canada"),
            ("Mars", "Jupiter"),
            ("Neptune", "Uranus"),
        ]:
            self.assertTrue(
                facts.route(f"Is {left} larger than {right}?")[1].startswith("No")
            )
            self.assertTrue(
                facts.route(f"Is {right} larger than {left}?")[1].startswith("Yes")
            )

    def test_same_source(self):
        hit = facts.route("Is Anguilla more populous than Canada?")[1]
        self.assertIn("UN WPP", hit)
        self.assertIn("40,307,070", hit)
        self.assertIn(
            "World Bank", facts.route("Is France more populous than Canada?")[1]
        )
