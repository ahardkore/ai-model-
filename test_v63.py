from unittest import TestCase
from unittest.mock import patch
import numpy as np
import fact48, packs08


class SemanticRank(TestCase):
    def test_shortlist(self):
        rows = [dict(subject=str(i)) for i in range(8)]
        with patch("semantic41.embed", return_value=np.eye(7)) as embed:
            ids, scores = fact48.semantic_candidates("q", rows, np.arange(8))
            self.assertEqual(list(ids), [7, 6, 5, 4, 3, 2])
            embed.assert_called_once_with(["q", "7", "6", "5", "4", "3", "2"])
            self.assertFalse(scores.any())

    def test_routes(self):
        with patch("fact48.respond") as respond:
            for cmd in ("/fact48", "/fact63"):
                packs08.reply("db", cmd + " question")
                respond.assert_called_with("db", "question", semantic=cmd == "/fact63")
