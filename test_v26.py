import unittest, math, json, hashlib
from pathlib import Path
import accuracy22, science07, stem07


class Conversions(unittest.TestCase):
    def test_units(self):
        for request, expected in [
            ("60 rpm to Hz", 1),
            ("1 Hz to rad/s", math.tau),
            ("1 m3 to L", 1000),
            ("1 Ws to kWh", 1 / 3600000),
            ("1 mH2O to Pa", 9806.65),
            ("32 F to C", 0),
            ("1 C to mC", 1000),
            ("1 F to uF", 1000000),
            ("1 fl oz to ml", 29.5735295625),
            ("1 kanna to l", 2.617),
        ]:
            with self.subTest(request=request):
                result = stem07.dispatch(stem07.translate("/convert " + request))
                self.assertTrue(
                    math.isclose(
                        float(result.split()[0]), expected, rel_tol=1e-8, abs_tol=1e-12
                    )
                )

    def test_audit(self):
        data = json.loads((accuracy22.ROOT / "v0.26/units.json").read_bytes())
        self.assertEqual(
            data["sha256"],
            hashlib.sha256(Path(science07.__file__).read_bytes()).hexdigest(),
        )
        self.assertEqual(
            sum(r["total"] for r in data["groups"].values()), data["total"]["total"]
        )
        rows = accuracy22.report()["results"]
        self.assertFalse(rows["Physical unit conversions (frozen)"]["blocked"])
        self.assertTrue(rows["Physical unit conversions (retest)"]["blocked"])
