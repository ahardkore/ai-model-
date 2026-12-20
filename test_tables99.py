from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from assistant import Assistant
import books, tables99, table_chat99


class TableTest(TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "db"
        self.file = Path(d.name) / "Sales.csv"
        self.app = Assistant(dict(profiles={"Default": ""}, index=False), self.path)
        self.file.write_text(
            "City,Profit,Region\nPortland,300,West\nBoston,180,East\nDenver,400,West\n"
        )
        books.learn(self.path, "s", self.file)

    def ask(self, q, session="s"):
        return self.app.ask("/table 1 " + q, session, "Local tools", "Default")[1]

    def test_projection(self):
        for q, expected in [
            ("Which city had the highest profit?", "Denver"),
            ("What was the profit in Boston?", "180"),
            ("What was the total profit?", "880"),
            ("What is the average profit in the West?", "350"),
            ("count rows where Region = East", "1"),
            ("sum Profit where Region = West", "700"),
        ]:
            with self.subTest(q=q):
                result = self.ask(q)
                self.assertEqual(result.splitlines()[0], expected)
                self.assertIn("Calculated", result)
        self.assertIn(
            "Estimated interpretation", self.ask("How many cities are in the West?")
        )

    def test_visibility(self):
        self.assertNotIn("880", self.ask("sum Profit", "other"))
        books.command(self.path, "s", "/removebook 1")
        self.assertNotIn("880", self.ask("sum Profit"))

    def test_chunks(self):
        self.file.write_text("Name,Amount\n" + '"hello,\nworld","1,000.10"\n' * 200)
        books.learn(self.path, "s", self.file)
        result = self.app.ask("/table 2 sum Amount", "s", "Local tools", "Default")[1]
        self.assertEqual(result.splitlines()[0], "200020")

    def test_integrity(self):
        for body in ["Name,Value\na,4 kg\nb,3 lb", "Name,Value\na,4\nb,"]:
            with self.assertRaises(ValueError):
                table_chat99.direct(tables99.parse(body), "sum Value")
        with self.assertRaises(ValueError):
            tables99.parse("A,B\n1")
        plan = table_chat99.direct(
            tables99.parse("Name,Value\na,4\nb,4"), "Which name has the highest Value?"
        )
        self.assertEqual(plan.values, ("a", "b"))
