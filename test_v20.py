import unittest, importlib.util
from unittest.mock import patch
import mobile20
from fetch20 import ROOT, MODEL


class MobileTests(unittest.TestCase):
    def test_optional(self):
        with patch.object(mobile20, "load", side_effect=FileNotFoundError):
            self.assertIn("fetch20.py", mobile20.respond("Body | Question"))
            self.assertIn("Use /extract20", mobile20.respond("missing"))

    @unittest.skipUnless(
        (ROOT / MODEL).exists()
        and importlib.util.find_spec("tokenizers")
        and importlib.util.find_spec("tflite_runtime"),
        "optional MobileBERT",
    )
    def test_late_answer(self):
        body = (
            "The grass is green. " * 90
            + "The experiment was conducted by Ada Lovelace in 1843."
        )
        answer, quote = mobile20.load().select(body, "Who conducted the experiment?")
        self.assertEqual(answer, "Ada Lovelace")
        self.assertIn(answer, quote)
