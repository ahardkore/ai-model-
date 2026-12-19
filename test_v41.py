import unittest
from unittest.mock import patch
import equation41, zim41


class Tools(unittest.TestCase):
    def test_linear(self):
        for a in (-5, -1, 2, 7):
            for x in (-3, 0, 19):
                self.assertTrue(
                    equation41.solve(f"{a}x + 1.25 = {a*x+1.25}").startswith(
                        f"x = {x}\n"
                    )
                )
        for eq in ("x=x", "x*x=1", "1/x=2", "x/x+x=1", "2=3"):
            self.assertIn("No verified", equation41.respond(None, eq))

    def test_retry(self):
        with patch.object(
            equation41.teacher11, "complete", side_effect=["bad", "x/2=3"]
        ):
            self.assertIn("x = 6", equation41.respond(object(), "half is three"))

    def test_archive(self):
        text = zim41.Text()
        text.feed("<script>ignored</script><p>Earth &amp; Moon</p>")
        self.assertEqual(text.parts, ["Earth & Moon"])
