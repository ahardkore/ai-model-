from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from assistant import Assistant
import books, graph99, packs08


class LinkedEvidence(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "chat"
        self.packs = self.root / "packs"
        self.app = Assistant(
            dict(profiles={"Default": ""}, packs_db=self.packs, index=False), self.path
        )

    def ask(self, q, session="s"):
        route, text = self.app.ask(q, session, "Local tools", "Default")
        self.assertEqual(route, "Knowledge graph")
        return text

    def test_provenance(self):
        value = self.ask(
            "What is the capital of the birth country of the winner of the 1921 Nobel Prize in Physics?"
        )
        self.assertEqual(value.splitlines()[0], "Berlin")
        self.assertIn("Albert Einstein → birth country → Germany", value)
        self.assertIn("mledoze/countries", value)
        self.assertIn(
            "modern borders", self.ask("Which country was Marie Curie born in?")
        )
        self.assertEqual(
            self.ask("/graph LHR > airport country > currency code").splitlines()[0],
            "GBP",
        )

    def test_reverse(self):
        self.assertEqual(
            self.ask("What is the ticker of Alphabet?").splitlines()[0], "GOOG; GOOGL"
        )
        self.assertIn(
            "Apple Inc.",
            self.ask("Which companies are headquartered in Cupertino, California?"),
        )
        self.assertTrue(
            self.ask("What sector is AAPL in?").startswith("Information Technology\n")
        )
        self.assertTrue(
            self.ask("What exchange is MSFT traded on?").startswith("Nasdaq\n")
        )
        self.assertIn(
            "No complete path", self.ask("/graph LHR > airport country > invented")
        )
        self.assertIn("airport country", self.ask("/graph relations"))

    def test_custom(self):
        file = self.root / "example.csv"
        file.write_text(
            "subject,relation,value,ref\nAura,prototype,Ray,log 1\nRay,producer,Fenn,log 2\nFenn,studio,Silo,log 3\nC++,producer,Fenn,log 4\nC,producer,Jay,log 5\n"
        )
        with packs08.connect(self.packs) as db:
            packs08.install(
                db,
                "lab",
                file,
                dict(title="Lab", source="example", license="CC0", version="1"),
            )
        q = "/graph pack:lab What is the studio of the producer of the prototype of Aura?"
        out = self.ask(q)
        self.assertEqual(out.splitlines()[0], "Silo")
        self.assertIn("log 2", out)
        self.assertTrue(
            self.ask("/graph pack:lab Fenn > ^producer").startswith("C++; Ray\n")
        )
        self.assertIn("No complete path", self.ask("/graph Aura > prototype"))
        with packs08.connect(self.packs) as db:
            packs08.remove(db, "lab")
        self.assertIn("installed pack", self.ask(q))

    def test_books(self):
        f = self.root / "notes.txt"
        f.write_text(
            "Amara invented Cloud Loom. Amara founded Indigo Lab. Indigo Lab is located in Turin."
        )
        books.learn(self.path, "s", f)
        q = "/graph books Cloud Loom > inventor > ^founder > location"
        text = self.ask(q)
        self.assertTrue(text.startswith("Turin\n"))
        self.assertIn("Amara invented Cloud Loom.", text)
        self.assertNotIn("Turin", self.ask(q, "other"))
        books.command(self.path, "s", "/removebook 1")
        self.assertNotIn("Turin", self.ask(q))

    def test_ambiguity(self):
        g = graph99.Graph()
        for i in range(2):
            g.fact(g.node("person", str(i), "Alex"), "town", str(i), "sample")
        self.assertIn("Ambiguous", g.follow("Alex", ["town"]))
        self.assertIsNone(g.follow("Alex", ["town"] * 7))

    def test_temporal(self):
        self.assertEqual(
            self.ask(
                "When was the Nobel Prize for Literature first awarded?"
            ).splitlines()[0],
            "1901",
        )
        self.assertEqual(
            self.ask(
                "/graph Nobel Peace Prize > earliest edition > winner"
            ).splitlines()[0],
            "Frédéric Passy; Henry Dunant",
        )
        graph = graph99.triples(
            [
                ("Fair", "show", "One", "A"),
                ("Fair", "show", "Two", "B"),
                ("One", "year", "1999", "C"),
            ]
        )
        self.assertIsNone(graph.follow("Fair", ["earliest show"]))
        self.assertIn("Partial result", graph.follow("Fair", ["show", "year"]))
