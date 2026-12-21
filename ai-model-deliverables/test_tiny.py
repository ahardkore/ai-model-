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

    def test_shards_match_single_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import shards
        text = 'the quick brown fox\njumps over the lazy dog\nÜber café ok\n' * 2
        cuts = [0, 17, 60, len(text)]
        with TemporaryDirectory() as folder:
            one = Path(folder)/'one.txt'
            one.write_text(text, encoding='utf8')
            parts = []
            for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
                parts.append(Path(folder)/f'part{i}.txt')
                parts[-1].write_text(text[a:b], encoding='utf8')
            whole, _ = shards.load([one])
            split, _ = shards.load(parts, separator='')
            self.assertEqual(whole, split)
            joined, _ = shards.load(parts)
            self.assertEqual(joined, '\n'.join(text[a:b] for a, b in zip(cuts, cuts[1:])))
            self.assertEqual(shards.counts(whole)[0], shards.counts(split)[0])
            np.testing.assert_array_equal(shards.counts(whole)[1], shards.counts(split)[1])
            np.testing.assert_array_equal(shards.tokens(whole, shards.counts(whole)[0])[0],
                                          shards.tokens(split, shards.counts(whole)[0])[0])
            from tiny import train
            a, b = train(whole, 3, width=8, context=5), train(split, 3, width=8, context=5)
            for key in a:
                np.testing.assert_array_equal(a[key], b[key])

    def test_vocab_counts_stable(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import shards
        with TemporaryDirectory() as folder:
            paths = []
            for name, body in (('a.txt', 'hello world\n'), ('b.txt', 'abc abc\n'), ('c.txt', 'zz!\n')):
                paths.append(Path(folder)/name)
                paths[-1].write_text(body, encoding='utf8')
            text, _ = shards.load(paths)
            chars, number = shards.counts(text)
            self.assertEqual(int(number.sum()), len(text))
            self.assertEqual(chars, sorted(set(text)))
            reverse, _ = shards.load(paths[::-1])
            reverse_chars, reverse_number = shards.counts(reverse)
            self.assertEqual(reverse_chars, chars)
            self.assertEqual(dict(zip(reverse_chars, reverse_number.tolist())),
                             dict(zip(chars, number.tolist())))
            # A shard with only known characters leaves the vocabulary and indices alone.
            extra = Path(folder)/'d.txt'
            extra.write_text('lo', encoding='utf8')
            grown, _ = shards.load(paths+[extra])
            grown_chars, grown_number = shards.counts(grown)
            self.assertEqual(grown_chars, chars)
            self.assertEqual(int(grown_number.sum()), len(grown))
            for i, c in enumerate(chars):
                # The shard adds one 'l', one 'o' and the separator newline.
                self.assertEqual(grown_number[i] - number[i], (c in 'lo') + (c == '\n'))

    def test_expand_and_unknown_characters(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import shards
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'sub').mkdir()
            (root/'sub'/'x.txt').write_text('x', encoding='utf8')
            (root/'y.txt').write_text('y', encoding='utf8')
            (root/'z.md').write_text('z', encoding='utf8')
            found = shards.expand([root, str(root/'*.txt'), root/'y.txt'])
            self.assertEqual([p.name for p in found], ['x.txt', 'y.txt'])
            with self.assertRaises(FileNotFoundError):
                shards.expand([root/'missing.txt'])
            with self.assertRaises(ValueError):
                shards.expand([str(root/'*.nothing')])
            chars, _ = shards.counts('abc')
            with self.assertRaises(ValueError):
                shards.tokens('abz', chars)
            ids, dropped = shards.tokens('abz', chars, drop_unknown=True)
            self.assertEqual((ids.tolist(), dropped), ([0, 1], 1))
            self.assertEqual(ids.dtype, np.uint16)

    def test_resume_grown_corpus(self):
        from tiny import train, forward
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder)/'state.npz'
            first = train('abcabcabc', 2, context=5, checkpoint=path)
            grown = train('abcabcabc'+'cbacba'*3+'ab', 4, context=5, checkpoint=path, resume=True)
            self.assertEqual(grown['chars'].tolist(), first['chars'].tolist())
            self.assertEqual(grown['E'].shape, first['E'].shape)
            with self.assertRaises(ValueError):
                train('abcabcabcZ', 1, context=5, checkpoint=path, resume=True)
            # A shrunken corpus that still uses only checkpoint characters is allowed.
            train('ab', 1, context=5, checkpoint=path, resume=True)

    def test_resume_rejects_changed_vocabulary(self):
        from tiny import train
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            path = Path(folder)/'state.npz'
            train('hello world', 2, context=4, checkpoint=path)
            for changed in ('hello world!', 'hello world ÿ', 'HELLO'):
                with self.assertRaises(ValueError):
                    train(changed, 1, context=4, checkpoint=path, resume=True)

    def test_legacy_checkpoint_resume(self):
        from tiny import train
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import json, hashlib
        text = 'a little training corpus'
        with TemporaryDirectory() as folder:
            path = Path(folder)/'state.npz'
            train(text, 3, context=5, checkpoint=path)
            with np.load(path, allow_pickle=False) as saved:
                arrays = {k: saved[k] for k in saved.files if k not in ('chars', 'pairs', 'signature')}
            digest = hashlib.sha256(text.encode()).hexdigest()
            arrays['signature'] = np.array(json.dumps([digest, 32, 5, 1]))
            np.savez(path, **arrays)
            resumed = train(text, 4, context=5, checkpoint=path, resume=True)
            for key, value in train(text, 7, context=5).items():
                np.testing.assert_array_equal(resumed[key], value)
            with self.assertRaises(ValueError):
                train(text+'x', 1, context=5, checkpoint=path, resume=True)

    def test_batch_and_seed(self):
        from tiny import train
        from tempfile import TemporaryDirectory
        from pathlib import Path
        text = 'abcdeabcdeabc'
        with TemporaryDirectory() as folder:
            path = Path(folder)/'state.npz'
            train(text, 2, checkpoint=path, batch=2, width=8, context=6, layers=2, heads=2, modern=True)
            resumed = train(text, 2, checkpoint=path, resume=True, batch=2, width=8, context=6, layers=2, heads=2, modern=True)
            for key, value in train(text, 4, batch=2, width=8, context=6, layers=2, heads=2, modern=True).items():
                np.testing.assert_array_equal(resumed[key], value)
            with self.assertRaises(ValueError):
                train(text, 1, checkpoint=path, resume=True, width=8, context=6, layers=2, heads=2, modern=True)
            a = train(text, 2, width=8, context=6, seed=1)
            b = train(text, 2, width=8, context=6, seed=2)
            self.assertFalse(np.array_equal(a['E'], b['E']))

    def test_cli_multi_shard(self):
        import subprocess, sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        root = Path(__file__).resolve().parent
        with TemporaryDirectory() as folder:
            data = Path(folder)/'data'
            data.mkdir()
            (data/'one.txt').write_text('alpha beta gamma\n', encoding='utf8')
            (data/'two.txt').write_text('delta epsilon\n', encoding='utf8')
            held = Path(folder)/'held.txt'
            held.write_text('beta and zeta', encoding='utf8')
            report = Path(folder)/'report.json'
            out = Path(folder)/'model.npz'
            proc = subprocess.run([sys.executable, str(root/'tiny.py'), '--data', str(data), '--data', str(data/'*.txt'),
                                   '--validation', str(held), '--report', str(report),
                                   '--width', '8', '--context', '6', '--steps', '2', str(out)],
                                  capture_output=True, text=True, cwd=folder)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn('corpus: 2 shards', proc.stdout)
            import json
            info = json.loads(report.read_text(encoding='utf8'))
            self.assertEqual(len(info['shards']), 2)
            self.assertEqual(info['dropped_held_out'], 1)
            self.assertTrue(out.exists())
            overlap = subprocess.run([sys.executable, str(root/'tiny.py'), '--validation', str(data/'one.txt'),
                                      str(data/'one.txt'), str(Path(folder)/'x.npz')],
                                     capture_output=True, text=True, cwd=folder)
            self.assertNotEqual(overlap.returncode, 0)
