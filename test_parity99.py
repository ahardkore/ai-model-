from unittest import TestCase, skipUnless
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory


@skipUnless(find_spec("jinja2"), "Optional inference audit")
class Audit(TestCase):
    def test_render(self):
        import parity99

        template = "{{ bos_token }}{% for m in messages %}{{ m.content }}{% endfor %}{%- generation -%}answer{%- endgeneration -%}"
        self.assertEqual(
            parity99.render(template, [dict(role="user", content="test")]), "testanswer"
        )

    def test_final_only(self):
        from budget99 import final

        self.assertEqual(final("incomplete"), "")
        self.assertEqual(final("prefix</think>\nParis"), "Paris")

    def test_input_integrity(self):
        from truth99 import sample

        with TemporaryDirectory() as d:
            file = Path(d) / "data"
            file.write_text("[]")
            with self.assertRaises(ValueError):
                list(sample(file, 0, 2))
