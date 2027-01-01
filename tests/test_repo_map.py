"""Repo map tests. No model, network, or filesystem beyond literals."""
import unittest

from repo_map import file_map, repo_map

PY_SOURCE = '''"""Module docstring."""
import os

LIMIT = 10
name: str = "x"


class Widget:
    def __init__(self):
        pass

    def render(self, width, **kw):
        pass

    def _hidden(self):
        pass


def helper(a, b, *args, **kwargs):
    return a


async def fetch(url):
    pass
'''


class RepoMapTests(unittest.TestCase):
    def test_python_map_lists_top_level_symbols(self):
        mapped = file_map('widget.py', PY_SOURCE)
        self.assertIn('widget.py (', mapped)
        self.assertIn('LIMIT = ...', mapped)
        self.assertIn('class Widget:', mapped)
        self.assertIn('def render(self, width, **kw)', mapped)
        self.assertIn('def helper(a, b, *args, **kwargs)', mapped)
        self.assertIn('async def fetch(url)', mapped)
        self.assertNotIn('_hidden', mapped)

    def test_broken_python_falls_back_to_text_patterns(self):
        mapped = file_map('broken.py', 'def broken(:\n    pass\n')
        self.assertIn('broken.py', mapped)

    def test_text_languages_use_declaration_patterns(self):
        js = 'export function runTask(id) {\n}\nconst config = {};\n'
        mapped = file_map('app.js', js)
        self.assertIn('runTask', mapped)
        self.assertIn('config', mapped)

    def test_map_is_bounded_and_truncation_is_marked(self):
        big = '\n'.join('def fn_%d():\n    pass\n' % i for i in range(300))
        mapped = repo_map({'big.py': big}, max_chars=200)
        self.assertLessEqual(len(mapped), 200 + len('\n... map truncated'))
        self.assertTrue(mapped.endswith('... map truncated'))

    def test_empty_and_non_dict_inputs(self):
        self.assertEqual(repo_map({}), '')
        self.assertEqual(repo_map(None), '')
        self.assertEqual(repo_map({'a.py': None}), '')

    def test_per_file_line_cap(self):
        many = '\n'.join('def fn_%d():\n    pass\n' % i for i in range(60))
        mapped = file_map('many.py', many)
        self.assertIn('... 36 more symbols', mapped)


if __name__ == '__main__':
    unittest.main()
