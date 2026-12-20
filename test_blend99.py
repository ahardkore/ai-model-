from unittest import TestCase
from unittest.mock import patch
import blend99


class Comparison(TestCase):
    def test_qualifiers(self):
        with patch(
            "blend99.example", return_value=("Who played the son?", "Leo", 1)
        ), patch("blend99.prose", return_value=("Eva", "Cast", 6, 2)) as read:
            self.assertTrue(
                blend99.answer(None, "Who played the son?").startswith("Leo\n")
            )
            read.assert_not_called()
            self.assertTrue(
                blend99.answer(None, "Who played the mother?").startswith("Eva\n")
            )
            self.assertIsNone(blend99.answer(None, "/read"))

    def test_missing(self):
        with patch("blend99.example", return_value=None), patch(
            "blend99.prose", side_effect=FileNotFoundError
        ):
            self.assertIsNone(blend99.answer(None, "Where did the ship go?"))
