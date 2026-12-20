from unittest import TestCase
import numpy as np
import numpy99, likelihood99


class RuntimeTests(TestCase):
    def test_causal_groups(self):
        q = np.zeros((2, 4, 2), dtype="f")
        k = np.zeros((2, 2, 2), dtype="f")
        v = np.arange(8, dtype="f").reshape(2, 2, 2)
        out = numpy99.attention(q, k, v)
        np.testing.assert_allclose(out[0], [0, 1, 0, 1, 2, 3, 2, 3])
        np.testing.assert_allclose(out[1], [2, 3, 2, 3, 4, 5, 4, 5])

    def test_rotation(self):
        x = np.random.default_rng(99).normal(size=(9, 2, 128)).astype("f")
        y = numpy99.rope(x, 1e6)
        np.testing.assert_array_equal(y[0], x[0])
        np.testing.assert_allclose(
            np.linalg.norm(y, axis=-1), np.linalg.norm(x, axis=-1), rtol=1e-6
        )

    def test_likelihood(self):
        logits = np.array([[1000, 1000], [2, 3]], dtype="f")
        scores = likelihood99.logprob(logits, [0, 1])
        np.testing.assert_allclose(
            scores, [-np.log(2), -np.log1p(np.exp(-1))], atol=1e-6
        )

    def test_norm(self):
        x = np.array([[0.0, 0.0], [3.0, 4.0]])
        np.testing.assert_allclose(
            numpy99.norm(x, np.ones(2), 1e-6), x / np.sqrt([[1e-6], [12.500001]])
        )
