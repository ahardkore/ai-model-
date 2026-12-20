from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from assistant import Assistant
import travel99 as t


class Travel(TestCase):
    def test_cities(self):
        self.assertEqual(t.city("Mills, Wyoming").zone, "America/Denver")
        self.assertEqual(t.city("São Paulo, Brazil"), t.city("Sao Paulo, BR"))
        self.assertTrue(t.route("What country is Paris in?").startswith("Which city?"))
        self.assertTrue(t.route("What state is Casper, WY in?").startswith("Wyoming\n"))
        self.assertIsNone(t.route("What country is the sun in?"))
        self.assertIsNone(t.route("/search distance from JFK to SFO"))

    def test_airports(self):
        self.assertEqual(len(t.airports()[0]), 9052)
        self.assertEqual(t.port("KCPR"), t.port("CPR"))
        self.assertTrue(
            t.route("What is the nearest airport to Mills, WY?").startswith("CPR (")
        )
        self.assertTrue(
            t.route("What is the IATA code for London Heathrow Airport?").startswith(
                "LHR\n"
            )
        )
        self.assertTrue(
            t.route("What country is LHR in?").startswith("United Kingdom\n")
        )

    def test_geometry(self):
        a, b = t.port("JFK"), t.port("LAX")
        self.assertEqual(t.distance(a, a), 0)
        self.assertEqual(t.distance(a, b), t.distance(b, a))
        self.assertAlmostEqual(t.distance(a, b), 3974, delta=5)
        self.assertTrue(
            t.route("How many miles from JFK to LAX?").startswith("2469.4 miles")
        )
        self.assertTrue(
            t.route("Distance from Paris, France to London, UK").startswith("343.8 km")
        )

    def test_time_transition(self):
        self.assertIn(
            "does not exist",
            t.route("Convert 2026-03-08 02:30 from New York, NY to Tokyo, Japan"),
        )
        both = t.route("Convert 2026-11-01 01:30 from New York, NY to Tokyo, Japan")
        self.assertIn("14:30 +0900 or 2026-11-01 15:30 +0900", both)
        self.assertIsNone(
            t.route("Convert 2026-02-30 10:00 from Osaka to Tokyo, Japan")
        )

    def test_dispatch(self):
        with TemporaryDirectory() as d:
            app = Assistant(
                dict(index=False, packs_db=Path(d) / "packs", profiles={"Default": ""}),
                Path(d) / "db",
            )

            def ask(q):
                return app.ask(q, "s", "Local tools", "Default")

            route, value = ask("Convert 2026-07-01 14:00 from Mills, WY to London, UK")
            self.assertEqual(route, "Travel")
            self.assertTrue(value.startswith("2026-07-01 21:00 +0100"))
            self.assertNotEqual(ask("Convert 5 miles to km")[0], "Travel")
            self.assertEqual(ask("What airport is CPR?")[0], "Travel")

    def test_zones_and_paraphrases(self):
        self.assertIn("Estimated near AAC", t.route("Time zone of El Arish, Egypt"))
        self.assertTrue(
            t.route("What's the airport code for KJFK?").startswith("JFK\n")
        )
        self.assertTrue(
            t.route("In which country is LHR airport located?").startswith(
                "United Kingdom\n"
            )
        )
        self.assertTrue(t.route("ICAO for LHR").startswith("EGLL\n"))
