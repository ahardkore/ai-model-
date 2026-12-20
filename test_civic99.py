from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
from assistant import Assistant
import civic99 as c


class Congress(TestCase):
    def test_transition(self):
        self.assertEqual(c.period("the 73rd congress"), ("1933-03-04", "1935-01-03"))
        self.assertEqual(c.period("the 74th congress")[0], "1935-01-03")
        self.assertIsNone(c.period("2024-02-30"))
        self.assertIsNone(c.period("the 120th congress"))
        self.assertIsNone(c.answer("Who represented Wyoming in the Senate in 2030?"))

    def test_delegations(self):
        full = c.answer("Who were Wyoming’s U.S. senators in 2007?")
        for name in ("Thomas", "Enzi", "Barrasso"):
            self.assertIn(name, full)
        early = c.answer("Who represented Wyoming in the Senate on January 15, 2007?")
        self.assertIn("Thomas", early)
        self.assertNotIn("Barrasso", early)
        self.assertIn(
            "Pelosi",
            c.answer(
                "Who represented California's 12th congressional district in the House in 2015?"
            ),
        )
        self.assertIsNone(
            c.answer(
                "Who represented California's 12th district in the Senate in 2015?"
            )
        )

    def test_member(self):
        for q, ref in [
            ("How old was Joe Biden when he first entered the Senate?", "30"),
            ("When was Senator Barack Obama born?", "1961-08-04"),
            ("What state did O000167 represent in the Senate?", "Illinois"),
            ("Which party was Barack Obama in during 2007?", "Democrat"),
        ]:
            self.assertEqual(c.answer(q).splitlines()[0], ref)
        self.assertIsNone(c.answer("When was Representative Barack Obama born?"))
        self.assertIsNone(
            c.answer("What state did Barack Obama represent in the Senate during 2014?")
        )

    def test_join(self):
        self.assertIn(
            "Illinois",
            c.answer(
                "What state did the US president in 2012 represent in the Senate?"
            ),
        )
        self.assertIn(
            "California",
            c.answer(
                "What state did the vice president in 2023 represent in the Senate?"
            ),
        )
        self.assertIn(
            "specify a date",
            c.answer("What state did the president in 2021 represent in the Senate?"),
        )

    def test_dispatch(self):
        with TemporaryDirectory() as d:
            app = Assistant(
                dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
                Path(d) / "db",
            )
            route, ans = app.ask(
                "Who were the senators from Illinois during the 110th Congress?",
                "s",
                "Local tools",
                "Default",
            )
            self.assertEqual(route, "Congress")
            self.assertIn("[O000167]", ans)

    def test_composition(self):
        answer = c.answer(
            "What was the party breakdown of the House and Senate on July 1, 2012?"
        )
        self.assertIn("Senate · Democrat: 51, Republican: 47, Independent: 2", answer)
        self.assertIn("House · Republican: 242, Democrat: 192", answer)
        self.assertIn("not caucus control", answer)
        self.assertIsNone(c.answer("Who controlled the Senate in 2021?"))
