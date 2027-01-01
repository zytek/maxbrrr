package main

import (
	"context"
	"testing"
	"time"
)

func TestDrained(t *testing.T) {
	for _, status := range []string{"", "control", "deadline", "completed"} {
		dir := t.TempDir()
		b := publicBlock{Width: 1, Seed: 301, Planned: 1, Seconds: 2, Attempts: []publicRow{{Task: "delta", Outcome: "pass", Service: 1, Validated: 2}}}
		if status != "" {
			atomicRecord(receiptName(dir, 301, 1), terminal{Seed: 301, Width: 1, Planned: 1, Drain: 3, Status: status})
		}
		finishBlock(dir, &b)
		if b.Complete != (status == "completed") || b.Seconds != 2 || status != "" && b.Drain != 3 {
			t.Fatal(b)
		}
	}
}
func TestMissingControl(t *testing.T) {
	dir := t.TempDir()
	b := publicBlock{Width: 1, Seed: 301, Planned: 1, Seconds: 2, Attempts: []publicRow{{Task: "delta", Outcome: "infra", Service: 1, Validated: 2}}}
	atomicRecord(receiptName(dir, 301, 1), terminal{Seed: 301, Width: 1, Planned: 1, Drain: 3, Status: "completed", Controls: 1})
	defer func() {
		if recover() == nil {
			t.Fatal("missing proof")
		}
	}()
	finishBlock(dir, &b)
}
func TestAdmissionReserve(t *testing.T) {
	now := time.Now()
	ctx, cancel := context.WithDeadline(context.Background(), now.Add(reserve+time.Second))
	defer cancel()
	if m, ok := cutoff(ctx, now, 90*time.Second); !ok || m != time.Second {
		t.Fatal(m)
	}
	if _, ok := cutoff(ctx, now.Add(time.Second), 90*time.Second); ok {
		t.Fatal("deadline admitted")
	}
	cancel()
	if _, ok := cutoff(ctx, now, 90*time.Second); ok {
		t.Fatal("canceled campaign")
	}
}
