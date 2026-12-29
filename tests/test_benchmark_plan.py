"""Offline checks for the campaign plan. No inference or credentials."""

import json
import tempfile
import unittest
from pathlib import Path

from typer.testing import CliRunner

from maxbrrr.benchmark_plan import ATTEMPTS, CORE, ORDER, STAGES, Job, check_results, plan
from maxbrrr.cli import app


class Plans(unittest.TestCase):
    def test_promotions(self):
        previous = []
        previous_stage = None
        for stage, counts in zip(
            STAGES, [(30, 197), (34, 247), (118, 855), (120, 879), (139, 1059)], strict=True
        ):
            jobs = plan(stage)
            self.assertEqual(len(jobs), len(set(jobs)))
            self.assertEqual((len(jobs), sum(ATTEMPTS[j.suite] for j in jobs)), counts)
            self.assertEqual(
                jobs,
                previous + plan(stage, after=previous_stage),
            )
            if stage != "baseline":
                self.assertTrue(
                    all(j.concurrency == (2 if j.suite == "repository-hard" else 1) for j in jobs)
                )
            else:
                self.assertEqual(jobs[-6:], plan("load"))
                self.assertEqual(jobs[-7], Job("repository-hard", 101, "high"))
                self.assertEqual(
                    sum(j.suite in ("application", "application-single") for j in jobs), 18
                )
            previous = jobs
            previous_stage = stage
        self.assertEqual(plan(), plan("qualification"))
        self.assertEqual(plan("extended"), plan() + plan("extended", after="qualification"))
        for stage in ("triage", "qualification", "load"):
            with self.assertRaises(ValueError):
                plan(stage, after="qualification")

    def test_qualification(self):
        expected = {Job(s, k, "high") for s in CORE for k in (101, 102, 103)}
        for suite in ("agent-probe", "tool-decisions", "sessions", "full"):
            expected.update(Job(suite, 101, e) for e in ("low", "xhigh"))
        expected.update(Job("journey", k, "xhigh") for k in (101, 102, 103))
        expected.update([Job("repository-hard", 101, "high", 2), Job("application", 101, "xhigh")])
        self.assertEqual(set(plan()), expected)

    def test_recommended_and_extension(self):
        jobs = plan("recommended")
        for suite in CORE:
            for seed, order in ORDER.items():
                self.assertTrue(all(Job(suite, seed, e) in jobs for e in order))
        for seed in range(101, 104):
            for suite, effort in (
                ("application-single", "high"),
                ("application", "xhigh"),
                ("repository-hard", "low"),
                ("repository-hard", "high"),
            ):
                self.assertIn(
                    Job(suite, seed, effort, 2 if suite == "repository-hard" else 1), jobs
                )
        self.assertIn(Job("repository-hard", 101, "xhigh", 2), jobs)
        self.assertEqual(
            plan("extended", "recommended"),
            [Job("repository-hard", i, "xhigh", 2) for i in (102, 103)],
        )

    def test_versioned_quality_budgets(self):
        old = plan("extended", original=True)
        self.assertTrue(all(j.concurrency == 1 for j in old))
        self.assertTrue(all("quality_budget" not in j.specification() for j in old))
        for job in plan("extended") + plan("load"):
            spec = job.specification()
            self.assertEqual(spec["quality_budget"], "quality-v1")
            self.assertEqual(spec["timeout_s"], 1200)
            self.assertEqual(spec["max_tokens_per_reply"], 32768)
            self.assertEqual(spec["thinking_budget_tokens"], 24576)
            if job.suite in (
                "application-single",
                "single-repair-quick",
                "agent-probe",
                "tool-decisions",
            ):
                self.assertIsNone(spec["pi_request_limit"])
                self.assertEqual(spec["limit"], 32768)
            else:
                self.assertEqual(spec["pi_request_limit"], 96)
                self.assertEqual(spec["pi_output_limit"], 32768)

    def test_load_separate_and_ordered(self):
        jobs = plan("load")
        self.assertEqual([j.concurrency for j in jobs], [2, 2, 2, 4, 4, 4])
        self.assertEqual(len(set(jobs)), 6)
        self.assertTrue(all(j.seed == 101 and j.suite == "mixed-agent" for j in jobs))
        self.assertTrue(set(jobs).isdisjoint(plan("extended")))

    def test_cli_and_budgets(self):
        runner = CliRunner()
        manifest = json.loads(runner.invoke(app, ["plan"]).output)
        self.assertEqual(manifest["attempts"], 247)
        self.assertEqual(manifest["jobs"], [j.specification() for j in plan()])
        queue = json.loads(runner.invoke(app, ["plan", "--format", "queue"]).output)
        self.assertEqual(queue, [j.queue_row() for j in plan()])
        self.assertIn(["application", 1, 101, "xhigh"], queue)
        for suite, timeout, cap, requests in (
            ("application", 600, 32768, 64),
            ("application-single", 600, 32768, None),
            ("repository-hard", 600, 16384, 64),
            ("sessions", 90, 16384, 64),
            ("agent-probe", 90, 2048, None),
            ("single-repair-quick", 600, 8192, None),
        ):
            spec = Job(suite, 101, "high", original=True).specification()
            self.assertEqual(
                (spec["timeout_s"], spec["max_tokens_per_reply"], spec["pi_request_limit"]),
                (timeout, cap, requests),
            )


class Results(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.jobs = [Job("full", 101, effort) for effort in ("high", "low")]
        self.paths = [Path(tmp.name) / f"{j.effort}.json" for j in self.jobs]
        for path, job in zip(self.paths, self.jobs, strict=True):
            record = {
                "id": path.stem,
                "protocol": "full-v1",
                "model": "test",
                "ended": "done",
                "interrupted": False,
                "conflicts": [],
                "duration_s": 9,
                "settings": {
                    "seed": 101,
                    "reasoning": job.effort,
                    "timeout_s": 1200,
                    "pi_output_limit": 32768,
                    "pi_request_limit": 96,
                    "thinking_budget_tokens": 24576,
                    "quality_budget": "quality-v1",
                    "concurrency": 1,
                    "seed_override": True,
                },
                "evidence": {"recipe_digest": "recipe", "input_digest": "same"},
                "attempts": [{"case": str(i), "cap": 32768, "status": "fail"} for i in range(16)],
            }
            path.write_text(json.dumps(record))

    def test_failures_count_once(self):
        self.assertEqual(check_results(self.jobs, self.paths), 18)
        for paths in (self.paths[:1], self.paths * 2):
            with self.assertRaises(ValueError):
                check_results(self.jobs, paths)

    def test_spark_requires_verified_dry_off(self):
        path = self.paths[0]
        record = json.loads(path.read_text())
        record.update(engine="infernix", model="qwen4")
        for value in (None, False, "0", 0.8, 0.0):
            if value is not None:
                record["evidence"]["recipe_dry_multiplier"] = value
            path.write_text(json.dumps(record))
            if type(value) is float and value == 0:
                self.assertEqual(check_results(self.jobs[:1], [path]), 9)
            else:
                with self.assertRaisesRegex(ValueError, "DRY"):
                    check_results(self.jobs[:1], [path])

    def test_loaded_time_is_separate_and_requires_overlap(self):
        record = json.loads(self.paths[1].read_text())
        record["settings"]["concurrency"] = 2
        jobs = [self.jobs[0], Job("full", 101, self.jobs[1].effort, 2)]
        self.paths[1].write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            check_results(jobs, self.paths)
        record["evidence"]["client_peak"] = 2
        self.paths[1].write_text(json.dumps(record))
        summary = {}
        self.assertEqual(check_results(jobs, self.paths, by_suite=summary, split_width=True), 18)
        self.assertEqual(
            {k: v["seconds"] for k, v in summary.items()}, {"full/C1": 9, "full/C2": 9}
        )

    def test_selected_usage_by_suite(self):
        path = self.paths[0]
        record = json.loads(path.read_text())
        for a, flag in zip(record["attempts"][:3], [0, 1, None], strict=True):
            a.update(
                status="pass",
                metrics={"previous_limits_exceeded": flag, "previous_time_exceeded": 0},
            )
        path.write_text(json.dumps(record))
        summary = {}
        self.assertEqual(check_results(self.jobs, self.paths, by_suite=summary), 18)
        self.assertEqual(
            summary["full"],
            {
                "seconds": 18,
                "attempts": 32,
                "passed": 3,
                "passed_in_time": 3,
                "within": 1,
                "exceeded": 1,
                "unknown": 1,
            },
        )

    def test_reject_incompatible_results(self):
        path = self.paths[1]
        original = path.read_text()
        for field, key, value in (
            ("settings", "timeout_s", 600),
            ("settings", "concurrency", 2),
            ("settings", "pi_request_limit", 64),
            ("settings", "pi_output_limit", 16384),
            ("settings", "thinking_budget_tokens", 12288),
            ("settings", "quality_budget", None),
            ("evidence", "recipe_digest", "changed"),
            ("evidence", "input_digest", "other"),
            ("attempts", "cap", 8192),
            ("attempts", "status", "running"),
            (None, "interrupted", True),
            (None, "conflicts", ["overlap"]),
        ):
            with self.subTest(key=key):
                record = json.loads(original)
                target = record[field] if field else record
                if field == "attempts":
                    target = target[0]
                target[key] = value
                path.write_text(json.dumps(record))
                with self.assertRaises(ValueError):
                    check_results(self.jobs, self.paths)
