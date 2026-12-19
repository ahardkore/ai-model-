from unittest import TestCase
from unittest.mock import patch
import numpy as np
import packs08, select65


class Selection(TestCase):
    def test_unique(self):
        items = [
            (
                dict(s=str(i), subject=f"where is city {i}", value="Europe"),
                0,
                1 - i / 100,
                None,
            )
            for i in range(20)
        ]
        pool, logits = select65.shortlist("Where is Paris?", items[:6], items)
        self.assertEqual(pool, items[:16])
        self.assertEqual(logits.shape, (16,))
        self.assertTrue(np.isfinite(logits).all())
        self.assertIn(select65.pick(pool, logits, 0.25), pool)

    def test_route(self):
        with patch("dense64.respond") as respond:
            for v in (64, 65):
                packs08.reply("db", f"/fact{v} test")
                respond.assert_called_with("db", "test", learned=v == 65)
