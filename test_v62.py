from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from assistant import Assistant
import polar62, teacher11


class ComparisonTests(TestCase):
    def test_alternative(self):
        self.assertFalse(polar62.polar("Are both rivers north or south of the city?"))
        self.assertFalse(polar62.polar("Which of these cities has the same climate?"))

    def test_routing(self):
        text = "Are both A and B rivers? | A :: A is a river. | B :: B is a mountain."
        with TemporaryDirectory() as d, patch.object(
            Assistant, "load_engine"
        ), patch.object(teacher11, "synthesize", return_value="No.") as generate, patch(
            "compare_docs52.respond", return_value="reader"
        ):
            app = Assistant(dict(profiles={"Default": ""}, index=False), Path(d) / "db")

            def ask(q, model=teacher11.NAME):
                return app.ask(q, "s", model, "Default")[1]

            self.assertEqual(ask(text, "Local tools"), "reader")
            generate.assert_not_called()
            for prefix in ("", "/bridge52 "):
                answer = ask(prefix + text)
                self.assertIn("answer: no", answer)
                self.assertIn("B is a mountain", answer)
            generate.return_value = "Unknown"
            self.assertEqual(ask(text), "reader")
