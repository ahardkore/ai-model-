from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from assistant import Assistant
from memory import history
import bank59


class BankTests(TestCase):
    def test_dialogue(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "chat.db"

            def ask(q):
                return Assistant(dict(profiles={"Default": ""}, index=False), p).ask(
                    q, "a", "Local tools", "Default"
                )[1]

            q = "What is the total voltage of my battery bank?"
            ask("My battery bank contains four 12-volt batteries connected in series.")
            for i in range(12):
                history(p, "a", append=(str(i), "unrelated"))
            ask("My shed battery bank uses two 6V batteries in parallel.")
            self.assertIn("48 V", ask(q))
            self.assertIn("amp-hour", ask("What is the capacity of my battery bank?"))
            ask("My battery bank now has 4 12V 100Ah batteries wired in parallel.")
            self.assertIn("= 12 V", ask(q))
            self.assertIn("400 Ah", ask("What is the capacity of my battery bank?"))
            self.assertIn("4800 Wh", ask("What is the energy of my battery bank?"))
            self.assertIsNone(bank59.route(p, "b", q))
            history(p, "a", clear=True)
            self.assertIsNone(bank59.route(p, "a", q))

    def test_missing(self):
        self.assertIn(
            "parallel?",
            bank59.rating(
                bank59.parse("My battery bank has two 3.7V batteries"), "voltage"
            ),
        )

    def test_ratings(self):
        from decimal import Decimal

        for n in (2, 3, 4, 8):
            for volts in (Decimal("3.7"), Decimal("12")):
                for mode in ("series", "parallel"):
                    data = bank59.parse(
                        f"My battery bank uses {n} {volts}V 50Ah batteries in {mode}"
                    )
                    values = {
                        "voltage": (n * volts if mode == "series" else volts, "V"),
                        "capacity": (50 if mode == "series" else n * 50, "Ah"),
                        "energy": (n * volts * 50, "Wh"),
                    }
                    for metric, (expected, unit) in values.items():
                        self.assertIn(
                            f"= {expected} {unit}.", bank59.rating(data, metric)
                        )
