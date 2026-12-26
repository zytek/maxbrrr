import unittest
from contextlib import redirect_stdout
from io import StringIO

from report import export, pages


class ReportTests(unittest.TestCase):
    def test_partial(self):
        self.assertEqual(list(pages(iter(["a", "b"]), 3)), [["a", "b"]])

    def test_order(self):
        out = StringIO()
        with redirect_stdout(out):
            export(iter(['{"rank":9,"id":"x"}', '{"rank":-1,"id":"y"}']), 2)
        self.assertEqual(out.getvalue(), "y\nx\n")
