import unittest

from catalog import apply_batch


class CatalogTests(unittest.TestCase):
    def test_import(self):
        stock, audit = {}, []
        self.assertEqual(apply_batch(stock, audit, iter([("x", 4)])), 1)
        self.assertEqual(stock, {"x": 4})
        self.assertEqual(audit, [("x", 4)])

    def test_negative(self):
        with self.assertRaisesRegex(ValueError, "^row 1$"):
            apply_batch({}, [], iter([("x", -1)]))
