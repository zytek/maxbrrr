import unittest

from history import Attempt, compare


class ComparisonTests(unittest.TestCase):
    def test_warning_and_regression(self):
        a = Attempt(
            "short.1",
            {"output_tokens": 512, "ttft_s": 0.25, "decode_tps": 100, "input_tokens": 512},
        )
        b = Attempt("short.1", {**a.metrics, "ttft_s": 0.3, "decode_tps": 90})
        report = compare([(a, b)])
        self.assertIn("| ttft_s | 0.25 | 0.3 | +20.0% warning |", report)
        self.assertIn("| decode_tps | 100 | 90 | -10.0% candidate |", report)

    def test_changed_outcome(self):
        a = Attempt("edit.1", {"elapsed_s": 5})
        b = Attempt("edit.1", {"elapsed_s": 0.1}, status="fail")
        self.assertEqual(compare([(a, b)]), "| edit.1 | pass → fail | new failure | — | — | — |\n")
