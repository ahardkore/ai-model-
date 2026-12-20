import unittest
try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, 'requires numpy')
class Optimizer(unittest.TestCase):
    def test_orthogonalize_spectrum(self):
        from optimizer import orthogonalize
        rng = np.random.default_rng(0)
        for shape in [(16,8),(8,16),(12,12),(64,64),(64,128)]:
            out = orthogonalize(rng.normal(size=shape))
            self.assertEqual(out.shape, shape)
            sv = np.linalg.svd(out, compute_uv=False)
            self.assertLess(sv.max()/sv.min(), 2.)
            np.testing.assert_allclose(np.linalg.norm(out), min(shape)**.5, rtol=1e-6)
            np.testing.assert_array_equal(orthogonalize(rng.normal(size=shape)*1e3, 5).shape, shape)

    def test_orthogonalize_rejects_vector(self):
        from optimizer import orthogonalize
        with self.assertRaises(ValueError):
            orthogonalize(np.ones(4))

    def test_orthogonalize_converges(self):
        from optimizer import orthogonalize
        rng = np.random.default_rng(1)
        g = rng.normal(size=(16,16))
        spread = lambda t: np.subtract(*np.linalg.svd(t, compute_uv=False)[[0,-1]].tolist())
        self.assertLess(spread(orthogonalize(g, 5)), spread(g))
        np.testing.assert_allclose(orthogonalize(g, 5), orthogonalize(g, 8), atol=1e-6)

    def test_muon_step(self):
        from optimizer import muon
        rng = np.random.default_rng(2)
        w = {'F': rng.normal(size=(6,12)).astype('f')}
        grad = {'F': rng.normal(size=(6,12))}
        m = {'F': np.zeros_like(w['F'])}
        v = {'F': np.zeros_like(w['F'])}
        before = w['F'].copy()
        muon(w, grad, m, v, ['F'], .02)
        self.assertTrue(np.isfinite(w['F']).all())
        self.assertTrue(np.isfinite(v['F']).all())
        self.assertEqual(v['F'].shape, (1,12))
        np.testing.assert_allclose(m['F'], .05*grad['F'], rtol=1e-6)
        step = w['F']-before
        # The orthogonalized update is rescaled per row, so only its scale is bounded.
        self.assertLess(float(np.linalg.norm(step)), 3*.02*2**.5)
        self.assertGreater(float(np.linalg.norm(step)), .5*.02*2**.5)
        again = {'F': before.copy()}
        muon(again, grad, {'F': np.zeros_like(w['F'])}, {'F': np.zeros_like(w['F'])}, ['F'], .02)
        np.testing.assert_array_equal(again['F'], w['F'])

    def test_adamw_decoupled_decay(self):
        from optimizer import adamw
        w = {'E': np.ones((2,2))}
        m, r = {'E': np.zeros((2,2))}, {'E': np.zeros((2,2))}
        adamw(w, {'E': np.zeros((2,2))}, m, r, ['E'], .1, 1, weight_decay=1.)
        np.testing.assert_allclose(w['E'], .9)

    def test_adamw_first_step(self):
        from optimizer import adamw
        w = {'E': np.zeros(3)}
        m, r = {'E': np.zeros(3)}, {'E': np.zeros(3)}
        adamw(w, {'E': np.array([1.,-2.,0.])}, m, r, ['E'], .01, 1)
        np.testing.assert_allclose(w['E'], [-.01,.01,0.], atol=1e-12)

    def test_lr_multiplier(self):
        from tiny import lr_multiplier
        self.assertEqual(lr_multiplier(0, 100, 10, 0.), 0.)
        self.assertEqual(lr_multiplier(5, 100, 10, 0.), .5)
        self.assertEqual(lr_multiplier(10, 100, 10, 0.), 1.)
        self.assertEqual(lr_multiplier(55, 100, 10, 0.), 1.)
        self.assertEqual(lr_multiplier(100, 100, 10, .5), 0.)
        self.assertAlmostEqual(lr_multiplier(80, 100, 10, .4), .5)
        self.assertAlmostEqual(lr_multiplier(100, 100, 10, .4, .1), .1)
        self.assertAlmostEqual(lr_multiplier(90, 100, 10, .4, .1), .325)

    def test_decay_multiplier(self):
        from tiny import decay_multiplier
        self.assertAlmostEqual(decay_multiplier(1, 100), 1.)
        self.assertAlmostEqual(decay_multiplier(101, 100), 0.)


if __name__ == '__main__':
    unittest.main()
