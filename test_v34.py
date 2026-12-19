from unittest import TestCase
from unittest.mock import patch
import correct34


class Correction(TestCase):
    def test_preserve(self):
        self.assertEqual(correct34.correct("Set a tmier!"), "Set a timer!")
        self.assertEqual(correct34.correct("timer 1234 中文"), "timer 1234 中文")

    def test_ambiguous(self):
        with patch.object(
            correct34, "vocabulary", return_value={"timer": 20, "tmeir": 2}
        ):
            self.assertEqual(correct34.correct("tmier"), "tmier")
