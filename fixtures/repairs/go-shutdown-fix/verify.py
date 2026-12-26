import json
from pathlib import Path

from grader import report, run

HIDDEN = b"""
package shutdown_test

import (
    "errors"
    "testing"
    "time"

    "example.org/shutdown"
)

func TestBlocked(t *testing.T) {
    in := make(chan int)
    called := make(chan struct{})
    done := make(chan error, 1)
    problem := errors.New("stop")
    go func() {
        done <- shutdown.Consume(in, func(value int) error {
            if value == 1 { close(called) }
            return problem
        })
    }()
    limit := time.After(2 * time.Second)
    select {
    case in <- 1:
    case <-limit: t.Fatal("no consumer")
    }
    select {
    case <-called:
    case <-limit: t.Fatal("no sink call")
    }
    for i := 2; i < 12; i++ {
        select {
        case in <- i:
        case <-done: t.Fatal("returned before drain")
        case <-limit: t.Fatal("producer blocked")
        }
    }
    close(in)
    select {
    case err := <-done: if err != problem { t.Fatal("wrong error") }
    case <-limit: t.Fatal("worker still running")
    }
}

func TestFirst(t *testing.T) {
    problem := errors.New("stop")
    in := make(chan int, 5)
    for i:=0; i<5; i++ { in <- i }
    close(in)
    calls := 0
    err := shutdown.Consume(in, func(value int) error {
        calls++
        if value == 2 { return problem }
        return nil
    })
    if err != problem || calls != 3 || len(in) != 0 { t.Fatal("bad error handling") }
}
"""

files = {name: Path(name).read_bytes() for name in ("go.mod", "consume.go", "consume_test.go")}
status, raw = run({**files, "hidden_test.go": HIDDEN}, "go", "test", "-json", "-timeout=6s", ".")
passed = set()
for line in raw.splitlines():
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if isinstance(event, dict) and event.get("Action") == "pass":
        passed.add(event.get("Test"))

report(
    existing_tests="TestComplete" in passed,
    blocked_producer="TestBlocked" in passed,
    first_error="TestFirst" in passed,
    suite_exit=status == 0,
)
