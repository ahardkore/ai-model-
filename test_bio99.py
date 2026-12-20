from unittest import TestCase
from unittest.mock import patch
import bio99


class Biography(TestCase):
    def test_dates(self):
        self.assertTrue(
            bio99.answer("When was Albert Einstein born?").startswith(
                "March 14, 1879\n"
            )
        )
        self.assertTrue(
            bio99.answer("What year did Ada Lovelace die?").startswith("1852\n")
        )
        self.assertIsNone(bio99.answer("Who was Alan Turing?"))
        self.assertIsNone(bio99.parse("Example (born February 30, 1910)"))

    def test_conflicts(self):
        with patch(
            "bio99.resolve",
            return_value=[
                ("A B", "Wikipedia", ["1900-01-01"]),
                ("A B", "Wikipedia", ["1901-01-01"]),
            ],
        ):
            self.assertIsNone(bio99.answer("When was A B born?"))
        with patch(
            "bio99.aliases",
            return_value={("alpha", "beta"): ["alpha a beta", "alpha b beta"]},
        ):
            self.assertFalse(bio99.resolve("alpha beta"))
