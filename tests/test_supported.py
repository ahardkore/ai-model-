"""Supported offline regression tier; experiments remain outside this directory.

New tests belong in tests/test_*.py and are discovered automatically. Legacy
modules are adapted here until they can be moved without breaking CLI usage.
"""
import unittest

LEGACY = '''test_grove_ollama test_chat_model_setup test_v88 test_stem07
 test_code_workspace test_hardening test_books test_tools test_studio
 test_workspace test_runtime test_assistant test_linked test_knowledge
 test_dialogue test_v99 test_tiny'''.split()


def load_tests(loader, standard_tests, pattern):
    suite = unittest.TestSuite([standard_tests])
    for module in LEGACY:
        suite.addTests(loader.loadTestsFromName(module))
    return suite
