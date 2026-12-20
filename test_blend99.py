from unittest import TestCase
from unittest.mock import MagicMock, patch
import numpy as np
import blend99


class Comparison(TestCase):
    def test_qualifiers(self):
        with patch(
            "blend99.example", return_value=("Who played the son?", "Leo", 1)
        ), patch("blend99.prose", return_value=("Eva", "Cast", 6, 2, 1.5, 0.5)) as read:
            self.assertTrue(
                blend99.answer(None, "Who played the son?").startswith("Leo\n")
            )
            read.assert_not_called()
            self.assertTrue(
                blend99.answer(None, "Who played the mother?").startswith("Eva\n")
            )
            self.assertIsNone(blend99.answer(None, "/read"))

    def test_prose_uses_wider_wikipedia_candidate_pool(self):
        fake_index = MagicMock()
        fake_index.is_file.return_value = True
        hits = [(f"Article {i}", f"Passage {i}", f"source {i}") for i in range(8)]
        with patch("wikipedia99.INDEX", fake_index), patch(
            "wikipedia99.shortlist", return_value=hits
        ) as shortlist, patch("blend99.evidence97.shortlist", return_value=[]), patch(
            "blend99.expand99.candidates", return_value=[]
        ), patch("blend99.cross74.scores", return_value=np.arange(8)), patch(
            "blend99.multiread99.read", return_value=[]
        ):
            self.assertIsNone(blend99.prose("Who is an example?"))
        shortlist.assert_called_once_with("Who is an example?", limit=8)

    def test_prose_does_not_expose_unsupported_reader_guess(self):
        fake_index = MagicMock()
        fake_index.is_file.return_value = False
        rows = [("Page", "Body with answer.", "source")]
        hit = ("answer", "Body with answer.", rows[0])
        with patch("wikipedia99.INDEX", fake_index), patch(
            "blend99.evidence97.shortlist", return_value=rows
        ), patch("blend99.expand99.candidates", side_effect=lambda q, old: old), patch(
            "blend99.cross74.scores", return_value=np.array([4.0])
        ), patch(
            "blend99.multiread99.read", return_value=[(hit, 4.0, 1.49, 1.0)]
        ), patch("verify99.estimate", return_value=0.9):
            self.assertIsNone(blend99.prose("Who wrote this?"))

    def test_answer_abstains_on_unsupported_passage_extract(self):
        weak = ("Lehe", "Wrong article", 4.0, 9.0, 1.49, 0.9)
        with patch("blend99.example", return_value=None), patch(
            "blend99.prose", return_value=weak
        ):
            self.assertIsNone(blend99.answer(None, "Where does the Andersen name come from?"))

    def test_supported_requires_all_three_signals(self):
        self.assertTrue(blend99.supported(("answer", "citation", 3, 0, 1.5, 0.5)))
        for result in (
            ("answer", "citation", 2.99, 9, 2, 0.9),
            ("answer", "citation", 3, 9, 1.49, 0.9),
            ("answer", "citation", 3, 9, 1.5, 0.49),
        ):
            self.assertFalse(blend99.supported(result))

    def test_missing(self):
        with patch("blend99.example", return_value=None), patch(
            "blend99.prose", side_effect=FileNotFoundError
        ):
            self.assertIsNone(blend99.answer(None, "Where did the ship go?"))
