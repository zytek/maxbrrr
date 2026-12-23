import unittest

from scrub import scrub


class TestScrub(unittest.TestCase):
    def test_flat(self):
        self.assertEqual(scrub({"id": 2, "token": 4}), {"id": 2, "token": "[hidden]"})
