from unittest import TestCase
from unittest.mock import Mock
from types import SimpleNamespace
import numpy as np
import spans94


class SpanRanking(TestCase):
    def test_boundaries(self):
        rows = [("a", 1, 1, "p", "Red fox"), ("b", 2, 3, "p", "Tin box")]
        net = Mock()
        net.tokenizer.encode.return_value = SimpleNamespace(
            ids=[1, 2], offsets=[(0, 3), (4, 7)]
        )
        net.infer.return_value = np.array([1, 10, 2, 1]), np.array([1, 2, 10, 1])
        original, hits, x = spans94.candidates(net, "Which animal?", rows)
        net.infer.assert_called_once()
        self.assertEqual(x.shape, (6, 23))
        for v, quote, row in hits:
            self.assertIn(v, quote)
            self.assertIn(quote, row[-1])
        self.assertIn(spans94.choose(original, hits, x), hits)

    def test_sliding_fallback(self):
        row = ("a", 1, 1, "p", "text " * 500)
        net = Mock()
        net.tokenizer.encode.return_value = SimpleNamespace(ids=[1] * 500)
        net.scored.return_value = 10, "text", "text text"
        self.assertEqual(
            spans94.choose(*spans94.candidates(net, "Question?", [row])),
            ("text", "text text", row),
        )
        net.infer.assert_not_called()
