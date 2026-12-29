"""Private journal matching on simulated, sequential Infernix screens."""

import json

import pytest
from typer.testing import CliRunner

from maxbrrr import history, infernix_log, sidecar, tasks
from maxbrrr.domain import Attempt, Run

BEFORE = b"private boot and workspace path\nreq#1 done | other\n"


def pair(i, messages=2, tools=4):
    cap, budget = ("16,384", "12,288") if tools == 4 else ("2,048", "1,536")
    spec = "mixed speculation accepted 1/5 (20%) | ngram 1/1 accepted, 1 rounds"
    timing = "TTFT 2.4s | total 600 ms | decode 112 tok/s"
    extra = ""
    if i == 8:
        spec = "mtp accepted 3/3 (100%)"
        timing = "TTFT 32.5 ms | total 58.9s | decode 84 tok/s"
        extra = ", control 25 | reasoning loop after 33 thinking tokens (19% repeated), concluded"
    suffix = f" | tools {tools}" if tools else ""
    return (
        f"INFO req#{i} started | openai-chat stream | {messages} messages | max output {cap}"
        f" | thinking xhigh, budget {budget}{suffix}\n"
        "INFO throughput | private details\n"
        f"INFO req#{i} done | openai-chat | stop token | prompt 1,000 | output 74"
        f" | cache 600 (60%, hybrid_endpoint) | {timing} | {spec} | thinking 33/{budget}{extra}\n"
    ).encode()


PROBES = [(1, 1)] * 2 + [(4, 1)] * 2 + [(7, 0)] * 2


def window(probes):
    return BEFORE + b"".join(
        pair(i, messages, tools)
        for i, (messages, tools) in enumerate(probes + [(2, 4), (4, 4)] + [(2, 4)] * 3, 2)
    )


AFTER = window(PROBES)
COMPLETE = "read-a pass, read-b pass, edit-a pass, edit-b pass, resume-a pass, resume-b pass"
PARTIAL = COMPLETE.replace("edit-a pass", "edit-a invalid_response").replace(
    "resume-a pass", "resume-a missing_prerequisite"
)


@pytest.fixture
def screen():
    return Run(
        id="screen",
        ended="2026-01-01T10:00:00Z",
        engine="infernix",
        model="test",
        evaluator="test",
        profile="example",
        protocol="screen-v1",
        settings={
            "concurrency": 1,
            "timing": "pi-json-v1",
            "mapped_effort": "xhigh",
            "pi_output_limit": 16384,
        },
        evidence={
            "preflight": "verified",
            "probe_passes": 6,
            "probe_results": COMPLETE,
            "thinking_budget": 12288,
            "reasoning": "xhigh",
        },
        attempts=[
            Attempt(
                case=case,
                status="pass",
                metrics={
                    "bridge_requests": n,
                    "input_tokens": 1000 * n,
                    "output_tokens": 74 * n,
                    "cached_tokens": 600 * n,
                    "reasoning_tokens": 33 * n + (24 if n == 2 else 0),
                },
            )
            for case, n in zip(tasks.SUITES["screen"], (2, 1, 1, 1), strict=True)
        ],
    )


def test_diagnostic_only(screen, tmp_path):
    run_path = tmp_path / "results/screen.json"
    initial = screen.model_dump_json()
    history.atomic(run_path, initial)
    before, after = tmp_path / "pre", tmp_path / "post"
    before.write_bytes(BEFORE)
    after.write_bytes(AFTER)

    def invoke():
        return CliRunner().invoke(
            sidecar.app, ["infernix", screen.id, str(before), str(after)], obj=tmp_path
        )

    result = invoke()
    assert result.exit_code == 0, result.output
    assert "private" not in result.output
    summary = json.loads(result.output)
    assert summary["overall"]["requests"] == 5
    assert summary["preflight_excluded"] == 6
    row = summary["jobs"]["go-cancellation-fix.1"]
    assert row["first_ttft_s"] == 0.0325
    assert row["loop_response_s"] == 58.9
    assert row["controlled_requests"] == row["loops_concluded"] == 1
    assert row["engine_thinking"] == 66 and row["pi_reasoning"] == 90
    assert row["control_tokens"] == 25
    assert row["mixed_acceptance"] == 4 / 8 and row["median_decode_tps"] == 98
    after.write_bytes(AFTER + b"req#13 private bad message\n")
    bad = invoke()
    assert bad.exit_code == 2 and "private" not in bad.output
    assert run_path.read_text() == initial and not (tmp_path / ".local").exists()


@pytest.mark.parametrize(
    "after",
    [
        AFTER[1:],
        AFTER[:-1],
        AFTER + pair(13),
        AFTER.replace(pair(9, 4), b""),
        AFTER.replace(b"req#9 started", b"req#8 started"),
        AFTER.replace(b"req#8 done", b"req#9 started"),
        AFTER.replace(b"req#12 done", b"req#12 cancelled"),
        AFTER.replace(b"tools 1", b"tools 4"),
        AFTER.replace(b"tools 4", b"tools 1"),
        AFTER.replace(b"thinking xhigh", b"thinking high"),
        AFTER.replace(b"budget 12,288", b"budget 15,000"),
        AFTER.replace(b"budget 1,536", b"budget 1,538"),
        AFTER.replace(b"33/12,288", b"33/12,289"),
        AFTER.replace(b"max output 16,384", b"max output 8,192"),
        AFTER.replace(b"3/3", b"4/3"),
        AFTER.replace(b"control 25", b"control -1"),
    ],
)
def test_bad_windows(screen, after):
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, after)


@pytest.mark.parametrize(
    "metric", ["bridge_requests", "input_tokens", "output_tokens", "cached_tokens"]
)
def test_check_per_job_even_if_total_matches(screen, metric):
    screen.attempts[0].metrics[metric] -= 1
    screen.attempts[1].metrics[metric] += 1
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, AFTER)


def test_unknown_is_not_zero(screen):
    partial = AFTER.replace(b" | mtp accepted 3/3 (100%)", b"").replace(b" | decode 84 tok/s", b"")
    overall = infernix_log.summary(screen, BEFORE, partial)["overall"]
    assert overall["mixed_acceptance"] is None and overall["median_decode_tps"] is None
    screen.settings["concurrency"] = 2
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, AFTER)


def test_budget_hit_differs_from_loop(screen):
    after = (
        AFTER.replace(b"total 58.9s", b"total 2m 53.7s")
        .replace(
            b"33/12,288, control 25 | reasoning loop after 33 thinking tokens (19% repeated), concluded",
            b"12,288/12,288, control 25",
        )
        .replace(
            b"output 74 | cache 600 (60%, hybrid_endpoint) | TTFT 32.5 ms",
            b"output 12,748 | cache 600 (60%, hybrid_endpoint) | TTFT 32.5 ms",
        )
    )
    screen.attempts[0].metrics["output_tokens"] = 12748 + 74
    summary = infernix_log.summary(screen, BEFORE, after)["overall"]
    assert summary["budget_hits"] == summary["controlled_requests"] == 1
    assert summary["loops_concluded"] == summary["loops_stopped"] == 0
    assert summary["controlled_response_s"] == 173.7


def test_skip_attested_probe_and_keep_pending_review_open(screen):
    screen.evidence.update(probe_passes=4, probe_results=PARTIAL)
    job = screen.attempts[1]
    job.status, job.error = "error", "adjudication_pending"
    job.metrics["review_pending"] = 1
    job.checks["no_pending"] = False
    job.answer_hash = "a" * 64
    report = infernix_log.summary(screen, BEFORE, window(PROBES[:-1]))
    assert report["preflight_excluded"] == 5 and report["preflight_skipped"] == 1
    assert report["attempts_covered"] == 4 and report["adjudication_pending"] == 1
    assert report["jobs"][job.key]["adjudication_pending"]
    assert report["overall"]["requests"] == 5
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, AFTER)
    job.answer_hash = None
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, window(PROBES[:-1]))


@pytest.mark.parametrize(
    ("results", "passes"),
    [
        (PARTIAL, 5),
        (PARTIAL.replace("edit-a invalid_response", "edit-a pass"), 5),
        (
            PARTIAL.replace(
                "edit-a invalid_response, edit-b pass", "edit-a pass, edit-b invalid_response"
            ),
            4,
        ),
        (PARTIAL.replace("edit-a invalid_response", "edit-a session_leak"), 4),
        (PARTIAL.replace("read-a", "read-b"), 4),
        (PARTIAL.replace("read-a pass", "read-a invalid_response"), 3),
        (PARTIAL.replace("resume-a missing_prerequisite, ", ""), 4),
        (None, 4),
    ],
)
def test_probe_order_chain_and_pass_count(screen, results, passes):
    screen.evidence.update(probe_passes=passes, probe_results=results)
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, window(PROBES[:-1]))


@pytest.mark.parametrize("status", ["pending", "running", "interrupted", "error"])
def test_unfinished_job_rejected_even_when_counts_match(screen, status):
    screen.attempts[0].status = status
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, AFTER)


def test_full_window_requires_exact_job_plan(screen):
    screen.protocol = "full-v1"
    screen.attempts = [screen.attempts[1].model_copy(update={"case": n}) for n in tasks.CORE]
    after = BEFORE + b"".join(pair(i, n, k) for i, (n, k) in enumerate(PROBES + [(2, 4)] * 16, 2))
    result = infernix_log.summary(screen, BEFORE, after)
    assert len(result["jobs"]) == 16
    screen.attempts.reverse()
    with pytest.raises(ValueError):
        infernix_log.summary(screen, BEFORE, after)


def test_requested_thinking_override_and_original_preflight(screen):
    screen.settings.update(pi_output_limit=32768, thinking_budget_tokens=24576)
    after = AFTER.replace(b"16,384", b"32,768").replace(b"12,288", b"24,576")
    assert infernix_log.summary(screen, BEFORE, after)["thinking_budget"] == 24576
    with pytest.raises(ValueError, match="thinking budget"):
        infernix_log.summary(screen, BEFORE, after.replace(b"24,576", b"12,288"))
