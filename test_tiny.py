import unittest
try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, 'requires numpy')
class Tiny(unittest.TestCase):
    def test_attention(self):
        from tiny import initialize, forward as run
        from functools import partial
        forward = partial(run, heads=2)
        w = initialize('abc', 4, 3, np.random.default_rng(0))
        w = {k:v.astype(float) for k,v in w.items()}
        ids = [0,1,0]
        targets = [1,0,2]
        np.testing.assert_allclose(forward(w, ids)[:2], forward(w, [0,1,2])[:2])
        _, grad = forward(w, ids, targets)
        for key, value in w.items():
            for index in np.ndindex(value.shape):
                old = value[index]
                value[index] = old + 1e-5
                plus = forward(w, ids, targets)[0]
                value[index] = old - 1e-5
                minus = forward(w, ids, targets)[0]
                value[index] = old
                self.assertAlmostEqual(grad[key][index], (plus-minus)/2e-5, places=6)

    def test_packed(self):
        from tiny import initialize, quantize, generate, load_model
        from tempfile import TemporaryDirectory
        from pathlib import Path
        w = initialize('abc', 8, 4, np.random.default_rng(3))
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'model.npz'
            np.savez(path, chars=list('abc'), heads=2, **quantize(w))
            loaded = load_model(path)
            for key, value in w.items():
                np.testing.assert_allclose(loaded[key], value, atol=abs(value).max()/253)
            self.assertEqual(len(generate(path, 'ab', 5)), 7)
            np.savez(path, chars=list('abc'), **w)
            self.assertEqual(len(generate(path, 'ab', 5)), 7)

    def test_resume(self):
        from tiny import train
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'state.npz'
            text = 'a little training corpus'
            train(text, 3, context=5, checkpoint=path)
            resumed = train(text, 4, context=5, checkpoint=path, resume=True)
            for key, value in train(text, 7, context=5).items():
                np.testing.assert_array_equal(resumed[key], value)
            with self.assertRaises(ValueError):
                train(text+'!', 1, context=5, checkpoint=path, resume=True)

    def test_cached_logits(self):
        from tiny import Engine, initialize, forward
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'test.npz'
            w = initialize('abc', 8, 4, np.random.default_rng(1))
            np.savez(path, chars=list('abc'), heads=2, **w)
            engine = Engine(path)
            cache = {}
            ids = []
            for token in [1,2,1,0,2,0,0]:
                ids = (ids + [token])[-4:]
                np.testing.assert_allclose(engine.logits(ids, cache), forward(w, ids, heads=2)[-1], atol=1e-6)

    def test_stacked(self):
        from tiny import train, forward, encode, sample
        text = 'banana bandana banana'
        w = train(text, 3, width=4, layers=2, merges=3)
        vocab = w['chars'].tolist()
        ids = encode(text, vocab, w['pairs'])
        self.assertLess(len(ids), len(text))
        self.assertEqual(''.join(vocab[i] for i in ids), text)
        w = {k:v.astype(float) for k,v in w.items() if v.dtype.kind == 'f'}
        def run():
            return forward(w, ids[:-1], ids[1:])
        _, grad = run()
        for key in w:
            w[key][0,0] += 1e-5
            plus = run()[0]
            w[key][0,0] -= 2e-5
            minus = run()[0]
            w[key][0,0] += 1e-5
            self.assertAlmostEqual(grad[key][0,0], (plus-minus)/2e-5, places=5)
        for k,p in [(1,1),(0,.1)]:
            self.assertEqual(sample(np.array([1.,3.]), np.random.default_rng(), 1,k,p), 1)

    def test_stacked_cache(self):
        from tiny import Engine, train, forward, quantize
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder)/'deep.npz'
            np.savez(path, **quantize(train('abcabcd', 2, width=8, heads=2, layers=3, context=5)))
            engine = Engine(path)
            cache = {}
            for ids in ([0,1], [0,1,2,3], [0,1,2,3,0], [1,2,3,0,1], [3,3,3]):
                ref = forward(engine.w, ids, heads=2)[-1]
                np.testing.assert_allclose(engine.logits(ids, cache), ref, atol=2e-6)

    def test_modern(self):
        from tiny import forward, train, Engine
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder)/'modern.npz'
            opts = dict(width=4, modern=True, layers=2, heads=2, clip=.2, warmup=5)
            checkpoint = Path(folder)/'state.npz'
            train('abcdeabcde', 2, checkpoint=checkpoint, **opts)
            model = train('abcdeabcde', 2, checkpoint=checkpoint, resume=True, **opts)
            for key, val in train('abcdeabcde', 4, **opts).items():
                np.testing.assert_array_equal(model[key], val)
            np.savez(path, **model)
            engine = Engine(path)
            ids = [1,2,3]
            np.testing.assert_allclose(engine.logits(ids, {}), forward(engine.w, ids, heads=2)[-1], atol=2e-6)
            w = {k:v.astype(float) for k,v in engine.w.items()}
            def run():
                return forward(w, ids, [2,3,4], 2)
            _, grad = run()
            for key, value in w.items():
                idx = np.unravel_index(abs(grad[key]).argmax(),value.shape)
                old = value[idx]
                value[idx] = old + 1e-5
                plus = run()[0]
                value[idx] = old - 1e-5
                minus = run()[0]
                value[idx] = old
                self.assertAlmostEqual(grad[key][idx], (plus-minus)/2e-5, places=5)

    def test_architecture_flags(self):
        from tiny import Engine, forward, train
        from tempfile import TemporaryDirectory
        from pathlib import Path
        opts = dict(width=8, context=6, heads=2, layers=2, rope=True, scaled_init=True,
                    qk_norm=True, relu2=True, embed_norm=True)
        model = train('abcabcabcabd', 4, **opts)
        self.assertEqual({k for k in model if model[k].dtype.kind == 'i'},
                         {'qk_norm', 'squared', 'embed_norm', 'heads', 'pairs'})
        with TemporaryDirectory() as folder:
            path = Path(folder)/'flags.npz'
            np.savez(path, **model)
            engine = Engine(path)
            cache = {}
            for ids in ([0,1,2], [0,1,2,0,1], [2,0,1,2]):
                np.testing.assert_allclose(engine.logits(ids, cache), forward(engine.w, ids, heads=2)[-1], atol=3e-6)
            packed = Path(folder)/'packed.npz'
            np.savez(packed, **__import__('tiny').quantize(model))
            self.assertEqual(len(Engine(packed).generate('ab', 3)), 5)
            w = {k: v.astype(float) if v.dtype.kind == 'f' else v for k,v in engine.w.items()}
            def run():
                return forward(w, ids[:-1], ids[1:], heads=2)
            _, grad = run()
            for name in ('Q','K','F','G','E','O'):
                index = np.unravel_index(abs(grad[name]).argmax(), w[name].shape)
                old = w[name][index]
                w[name][index] = old+1e-4
                plus = run()[0]
                w[name][index] = old-1e-4
                minus = run()[0]
                w[name][index] = old
                self.assertAlmostEqual(grad[name][index], (plus-minus)/2e-4, places=4)

    def test_scaled_init(self):
        from tiny import initialize
        w = initialize('abc', 4, 3, np.random.default_rng(0), scaled=True)
        self.assertFalse(w['G'].any())
        self.assertLess(abs(w['O']).max(), .01)
        self.assertGreater(abs(w['E']).max(), .5)
        self.assertEqual(set(w), set(initialize('abc', 4, 3, np.random.default_rng(0))))

    def test_muon_resume(self):
        from tiny import train
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            checkpoint = Path(folder)/'state.npz'
            opts = dict(width=8, layers=2, heads=2, modern=True, muon=True,
                        weight_decay=.02, warmdown=.5, warmup=2, horizon=4)
            train('abcdeabcdeabc', 2, checkpoint=checkpoint, **opts)
            model = train('abcdeabcdeabc', 2, checkpoint=checkpoint, resume=True, **opts)
            for key, value in train('abcdeabcdeabc', 4, **opts).items():
                np.testing.assert_array_equal(model[key], value)
            for change in (dict(muon=False), dict(weight_decay=.01), dict(warmdown=0.), dict(qk_norm=True)):
                with self.assertRaises(ValueError):
                    train('abcdeabcdeabc', 1, checkpoint=checkpoint, resume=True, **dict(opts, **change))

    def test_native(self):
        from pathlib import Path
        if not Path(__file__).with_name('grove.so').exists():
            self.skipTest('Build grove.so to test native inference')
        from native import Matrix
        rng = np.random.default_rng(9)
        w = rng.integers(-127,128,(19,7),dtype=np.int8)
        a = rng.normal(size=(4,19)).astype('f')
        a[0] = 0
        scale = abs(a).max(axis=1,keepdims=True)/127
        q = np.rint(a/np.where(scale,scale,1)).astype(np.int32)
        np.testing.assert_allclose(a @ Matrix(w,.01), (q @ w)*scale*.01, rtol=1e-6)

    def test_rotary_grouped(self):
        from tiny import train, Engine, forward
        from pathlib import Path
        from tempfile import TemporaryDirectory
        model = train('abcabcabcabc', 3, width=16, heads=4, kv_heads=2,
                      modern=True, rope=True, context=6, layers=2)
        with TemporaryDirectory() as folder:
            path = Path(folder)/'test.npz'
            np.savez(path, **model)
            engine = Engine(path)
            cache = {}
            for ids in ([0,1], [0,1,2,0], [0,1,2,0,2,1], [1,2,0,2,1,0]):
                ref = forward(engine.w, ids, heads=4)[-1]
                np.testing.assert_allclose(engine.logits(ids,cache), ref, atol=3e-6)
            self.assertEqual(cache['K'].shape, (6,2,4))
            w = {k:v.astype(float) for k,v in engine.w.items()}
            def run():
                return forward(w, ids[:-1], ids[1:], heads=4)
            _, grad = run()
            for name in ('Q','K','V','K1','E'):
                index = np.unravel_index(abs(grad[name]).argmax(),w[name].shape)
                old = w[name][index]
                w[name][index] = old+1e-5
                plus = run()[0]
                w[name][index] = old-1e-5
                minus = run()[0]
                w[name][index] = old
                self.assertAlmostEqual(grad[name][index], (plus-minus)/2e-5, places=5)

    def test_native_attention(self):
        from pathlib import Path
        if not Path(__file__).with_name('grove.so').exists():
            self.skipTest('Build grove.so to test native attention')
        from native import attention
        from tiny import softmax
        rng = np.random.default_rng(2)
        for rows in (1,3,9):
            q = rng.normal(size=(rows,4,8)).astype('f')
            k,v = rng.normal(size=(2,9,2,8)).astype('f')
            actual = attention(q,k,v)
            for i in range(rows):
                end = 9-rows+i+1
                for h in range(4):
                    weights = softmax(k[:end,h//2] @ q[i,h] / np.sqrt(8))
                    np.testing.assert_allclose(actual[i,h], weights @ v[:end,h//2], atol=1e-6)
