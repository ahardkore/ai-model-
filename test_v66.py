from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from assistant import Assistant
import track66


class GroupTracking(TestCase):
    def test_chat(self):
        with TemporaryDirectory() as d:
            bot = Assistant(
                dict(profiles={"Default": ""}, index=False), Path(d) / "session.db"
            )
            story = "Jo picked up a pen. Jo and Lee went to the lab. Then they walked to the hall. Jo dropped the pen. Afterwards she went to the park."
            for i, (q, expected) in enumerate(
                [
                    ("Where is the pen?", "hall"),
                    ("Where is Jo?", "park"),
                    ("Where is Lee?", "hall"),
                    ("Where was the pen before the hall?", "lab"),
                ]
            ):
                for text in (story + " " + q, "/track " + story + " | " + q):
                    with self.subTest(text=text):
                        answer = bot.ask(text, str(i), "Local tools", "Default")[1]
                        self.assertEqual(answer.split(" · ")[0], expected)

    def test_ambiguous(self):
        for story in [
            "She went to Rome.",
            "Jo and Lee walked to the lab. Then he went to the hall.",
            "Jo went to Paris. They went to Rome.",
            "Jo and Lee took a pen.",
        ]:
            self.assertIsNone(track66.solve(story, "Where is Jo?"))
