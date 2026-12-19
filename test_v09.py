import hashlib, json, random, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import choice09, extract09, language, tokenizer09, word09, qwen09
from dialogue import prompt
from arithmetic09 import template


class Accuracy(unittest.TestCase):
    def test_merge_equivalence(self):
        rng = random.Random(7)
        corpus = ["".join(rng.choices("aab bbbcxy🙂é", k=100)) for _ in range(70)]
        v, p = tokenizer09.fit(corpus, 200)
        encoder = tokenizer09.Encoder(p)
        for text in corpus[:8] + ["a" * 73, "é" * 20]:
            message = prompt(text)
            tokens = encoder(message)
            self.assertEqual(tokens, language.encode(message, v, p))
            self.assertEqual((tokens[0], tokens[-1]), (256, 257))

    def test_choice_order(self):
        a = ["oak", "rose", "wheat", "dog"]
        q = "Which animal barks?"
        score = lambda a: choice09.scores(choice09.features(q, a))
        np.testing.assert_allclose(score(a), score(a[::-1])[::-1], atol=1e-4)
        self.assertTrue(np.isfinite(score(["!", "!"])).all())
        self.assertIn("Use /choose", choice09.respond("invalid"))

    def test_quantized_embeddings(self):
        vocab, table, scales = choice09.table()
        self.assertEqual(table.shape, (len(vocab), 256))
        self.assertEqual(table.dtype, np.int8)
        self.assertTrue((scales > 0).all())
        self.assertGreater(
            choice09.vector("car") @ choice09.vector("automobile"),
            choice09.vector("car") @ choice09.vector("strawberry"),
        )

    def test_extraction_is_contiguous(self):
        body = "The experiment was conducted by Ada Lovelace in 1843."
        value, quote = extract09.select(body, "Who conducted the experiment?")
        self.assertEqual(value, "Ada Lovelace")
        self.assertIn(quote, body)
        self.assertIn(value, quote)
        self.assertIn("Use /extract", extract09.respond("missing"))

    def test_template(self):
        row = {"answer": "<<4*3=12>> items. <<12-5=7>>\n#### 7"}
        code = template(row, word09.parse("4 boxes of 3 minus 5"))
        self.assertEqual(word09.calculate(code, [8, 3, 4])[0], 20)
        self.assertIsNone(word09.calculate("x0 x1 /", [1, 0]))
        self.assertIsNone(template({"answer": "<<f(4)=4>>\n#### 4"}, word09.parse("4")))

    def test_qwen_labels(self):
        fake = SimpleNamespace(
            tokenize=lambda b, **kw: [b[0]] if len(b) == 1 else [5, 7],
            reset=lambda: None,
            n_ctx=lambda: 32,
            eval=lambda x: None,
            _ctx=SimpleNamespace(get_logits=lambda: {65: -1, 66: 2, 67: 0}),
        )
        self.assertEqual(qwen09.predict(fake, "Question?", ["one", "two", "three"]), 1)
        self.assertIn("choice 2", qwen09.choose(fake, "Question? | one | two | three"))

    def test_reports(self):
        result = json.loads(Path("releases/v0.9/benchmark.json").read_text())
        self.assertEqual(sum(x["total"] for x in result["fresh"].values()), 10000)
        for x in result["fresh"].values():
            self.assertEqual(x["new"] - x["old"], x["fixed"] - x["regressed"])
        for path in (choice09.MODEL, choice09.VECTORS, extract09.MODEL):
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(), result["sha256"][path.name]
            )

    def test_distributed_batch_partition_and_mask(self):
        try:
            import pretrain09
        except ImportError:
            self.skipTest("requires optional torch")
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "chat.jsonl"
            p.write_text(
                json.dumps(
                    dict(user="a very long question", assistant="abcdefghijklmnopqrstuvwxyz")
                )
                + "\n"
            )
            args = SimpleNamespace(chat=True, batch=1, length=5)
            rank = lambda r: list(pretrain09.batches(p, tokenizer09.Encoder([]), args, r, 2))
            targets = [
                int(i)
                for pair in zip(rank(0), rank(1))
                for _, y in pair
                for i in y.flatten()
                if i != -100
            ]
            self.assertEqual(targets, list(b"abcdefghijklmnopqrstuvwxyz") + [258])
