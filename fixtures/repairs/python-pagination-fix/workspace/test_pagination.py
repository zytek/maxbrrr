import unittest

from pagination import page


class ExportTests(unittest.TestCase):
    def test_first_page(self):
        rows = [(4, 27), (5, 28), (6, 32)]
        self.assertEqual(page(rows, 2), (rows[:2], (5, 28)))

    def test_resume(self):
        rows = [(4, 27), (5, 28), (6, 32)]
        self.assertEqual(page(rows, 5, (5, 28)), ([(6, 32)], None))

    def test_invalid_limit(self):
        with self.assertRaises(ValueError):
            page([], 0)
