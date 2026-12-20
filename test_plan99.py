from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
import planner99 as p, book_plan99 as b, books, graph99
from assistant import Assistant


class Plans(TestCase):
    def test_bridges(self):
        self.assertEqual(
            p.plan("award", "currency code"),
            ["winner", "birth country", "currency code"],
        )
        self.assertEqual(p.plan("ticker", "sector"), ["^ticker", "sector"])
        self.assertIsNone(p.plan("ticker", "ticker"))
        self.assertIsNone(p.plan("capital", "capital"))
        self.assertIsNone(p.plan("airport", "headquarters"))

    def test_aliases(self):
        self.assertEqual(
            p.locate("what is the ISO currency code for JFK airport?")[0], "jfk airport"
        )
        self.assertIsNone(p.locate("Compare France and Japan"))
        self.assertIsNone(p.locate("/sources Microsoft"))
        self.assertEqual(
            p.locate("What prize went to Albert Einstein?")[0], "albert einstein"
        )
        self.assertEqual(
            p.locate("What is the currency in South Korea?")[0], "south korea"
        )

    def test_weights(self):
        m = p.load()
        self.assertEqual(set(m["classes"]), set(p.GOALS) | {"other"})
        self.assertEqual(m["bothW"].shape, (17, 4480))
        with patch("semantic41.embed", side_effect=FileNotFoundError):
            self.assertIn(
                "Japanese yen", p.answer("What money should I bring to Japan?")
            )
            self.assertIn(
                "MSFT → exchange", p.answer("Which stock exchange lists Microsoft?")
            )
            for q in [
                "When did Starbucks become publicly traded?",
                "Which of these is NOT a state capital?",
                "What currency did France use before 1990?",
                "Which country is north of Spain?",
            ]:
                self.assertIsNone(p.answer(q))

    def test_dispatch(self):
        with TemporaryDirectory() as d, patch(
            "semantic41.embed", side_effect=ImportError
        ):
            root = Path(d)
            app = Assistant(
                dict(
                    index=False,
                    packs_db=root / "packs",
                    profiles={"Default": "", "Brief": ""},
                ),
                root / "db",
            )
            q = "What money should I bring to Japan?"
            route, value = app.ask(q, "s", "Local tools", "Default")
            self.assertEqual(route, "Semantic planner")
            self.assertTrue(value.startswith("Japanese yen\n"))
            self.assertNotEqual(
                app.ask(q, "other", "Local tools", "Brief")[0], "Semantic planner"
            )
            self.assertEqual(
                app.ask("/plan " + q, "other", "Local tools", "Brief")[1], value
            )
            self.assertNotEqual(
                app.ask(
                    "What is the capital of France?", "s", "Local tools", "Default"
                )[0],
                "Semantic planner",
            )

    def test_book_sources(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            db = root / "db"
            f = root / "story.txt"
            f.write_text(
                "Amara invented River Lens. Amara founded Indigo Lab. Indigo Lab is located in Turin."
            )
            books.learn(db, "s", f)
            q = "Where is the company founded by the inventor of River Lens?"

            def vectors(texts):
                return np.ones((len(texts), 1))

            b.prototypes.cache_clear()
            self.addCleanup(b.prototypes.cache_clear)
            with patch("semantic41.embed", side_effect=vectors):
                value = b.answer(db, "s", q)
                self.assertTrue(value.startswith("Turin\n"))
                self.assertEqual(value.count("story.txt #"), 3)
                self.assertIsNone(b.answer(db, "other", q))
                books.command(db, "s", "/removebook 1")
                self.assertIsNone(b.answer(db, "s", q))

    def test_missing_book_hop(self):
        g = graph99.triples([("Device", "inventor", "Sam", "A")])
        self.assertEqual(b.paths(g, "device"), [("inventor",)])
        self.assertIsNone(b.identify(g, "Did Sam make Device?"))
