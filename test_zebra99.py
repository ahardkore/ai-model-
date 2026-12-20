import unittest

import zebra99


class ZebraTests(unittest.TestCase):
    def test_unique_solution_and_answers(self):
        houses = zebra99.solution()
        self.assertEqual(len(houses), 5)
        self.assertEqual(zebra99.answer('Who owns the zebra?').split(' · ')[0], 'Japanese')
        self.assertEqual(zebra99.answer('Who drinks water').split(' · ')[0], 'Norwegian')
        self.assertIn('House 5: Japanese, green, zebra, coffee, Parliaments', zebra99.answer('/zebra'))

    def test_explicit_command_in_chat(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from assistant import Assistant

        with TemporaryDirectory() as tmp:
            app = Assistant({'profiles': {'Default': ''}, 'index': False}, Path(tmp) / 'chat.db')
            route, text = app.ask('/zebra', 'session', 'Local tools', 'Default')
            self.assertEqual(route, 'AIMA Zebra solver')
            self.assertIn('Zebra: Japanese; water: Norwegian.', text)

    def test_narrow_scope(self):
        self.assertIsNone(zebra99.answer('Who owns a zebra?'))
        self.assertIsNone(zebra99.answer('Solve this: Japanese owns the zebra'))

    def test_inconsistent_clues_fail_closed(self):
        clues = zebra99.CLUES + (("nation", "Japanese", "=", "pet", "dog"),)
        self.assertEqual(zebra99._solve(clues=clues), [])


if __name__ == '__main__':
    unittest.main()
