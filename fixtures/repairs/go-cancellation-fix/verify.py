import json
from pathlib import Path

from grader import report, run

# Synchronize through the channels. No sleep to guess when Forward started.
HIDDEN = b"""
package pipeline_test

import (
    "context"
    "runtime"
    "testing"
    "time"

    "example.org/pipeline"
)

func TestCanceledBeforeStart(t *testing.T) {
    ctx, cancel := context.WithCancel(context.Background())
    cancel()
    for i := 0; i < 32; i++ {
        in, out := make(chan int, 1), make(chan int, 1)
        in <- 7
        if err := pipeline.Forward(ctx, in, out); err != context.Canceled || len(in) != 1 {
            t.Fatal("consumed input or wrong error")
        }
        assertClosed(t, out)
    }
}

func assertClosed(t *testing.T, out <-chan int) {
    t.Helper()
    select {
    case _, open := <-out:
        if open { t.Fatal("unexpected output") }
    default:
        t.Fatal("output still open")
    }
}

func assertStopped(t *testing.T, before int) {
    t.Helper()
    until := time.Now().Add(250 * time.Millisecond)
    for runtime.NumGoroutine() > before {
        if time.Now().After(until) { t.Fatal("worker still running") }
        runtime.Gosched()
    }
}

func TestIdleInput(t *testing.T) {
    before := runtime.NumGoroutine()
    ctx, cancel := context.WithTimeout(context.Background(), 100*time.Millisecond)
    defer cancel()
    out := make(chan int)
    done := make(chan error, 1)
    go func() { done <- pipeline.Forward(ctx, make(chan int), out) }()
    select {
    case err := <-done:
        if err != context.DeadlineExceeded { t.Fatal("wrong deadline error") }
    case <-time.After(time.Second):
        t.Fatal("blocked on input")
    }
    assertClosed(t, out)
    assertStopped(t, before)
}

func TestBlockedOutput(t *testing.T) {
    before := runtime.NumGoroutine()
    ctx, cancel := context.WithCancel(context.Background())
    defer cancel()
    in, out := make(chan int), make(chan int)
    done := make(chan error, 1)
    go func() { done <- pipeline.Forward(ctx, in, out) }()
    select {
    case in <- 42:
    case <-time.After(time.Second):
        t.Fatal("input never received")
    }
    cancel()
    select {
    case err := <-done:
        if err != context.Canceled { t.Fatal("wrong cancellation error") }
    case <-time.After(time.Second):
        t.Fatal("blocked on output")
    }
    assertClosed(t, out)
    assertStopped(t, before)
    close(in)
}
"""


def tests(files, *, original=False):
    # On the original worker run just the requested regression. The timeout
    # applies to the test binary, excluding the cold build and unrelated tests.
    flags = ["-run=^TestRegression$", "-timeout=2s"] if original else ["-timeout=5s"]
    status, output = run(files, "go", "test", "-json", "-count=1", *flags, ".")
    outcomes = {}
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(event, dict):
            continue
        if original and str(event.get("Output", "")).startswith(("panic:", "fatal error:")):
            # Go may report a failed test before printing a panic or a suite timeout.
            return status, {}
        if isinstance(event.get("Test"), str):
            if original and event.get("Action") == "fail":
                elapsed = event.get("Elapsed")
                if type(elapsed) not in (int, float) or not 0 <= elapsed <= 2:
                    continue
            outcomes[event["Test"]] = event.get("Action")
    return status, outcomes


base = {name: Path(name).read_bytes() for name in ("go.mod", "worker.go", "worker_test.go")}
original = Path(__file__).with_name("original.go").read_bytes()
regression = Path("regression_test.go")
extra = regression.read_bytes() if regression.exists() else b""
status, results = tests(
    {
        **base,
        "hidden_test.go": HIDDEN,
    }
)
red_green = False
if extra:
    candidate = {**base, "regression_test.go": extra}
    green, fixed = tests(candidate)
    red, broken = tests({**candidate, "worker.go": original}, original=True)
    red_green = (
        green == 0
        and fixed.get("TestRegression") == "pass"
        and red == 1
        and broken.get("TestRegression") == "fail"
    )

report(
    existing_tests=results.get("TestForward") == "pass",
    canceled_before_start=results.get("TestCanceledBeforeStart") == "pass",
    idle_input=results.get("TestIdleInput") == "pass",
    blocked_output=results.get("TestBlockedOutput") == "pass",
    suite_exit=status == 0,
    regression_test=red_green,
)
