package main

import (
	"context"
	"os"
	"strings"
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

func TestVerifiedLaneControl(t *testing.T) {
	dir := t.TempDir()
	q := load("delta")
	nonce := strings.Repeat("0", 32)
	wire := jobBytes(q, q.Ref, 0, nonce)
	var stdout []byte
	for _, c := range q.Cases {
		stdout = append(stdout, c.Want...)
		stdout = append(stdout, '\n')
	}
	buf := encode(map[string]any{"request": digest(wire), "code": 0, "timeout": false, "truncated": false, "start": 1.2, "seconds": .05, "stdout": stdout, "stderr": ""})
	g := reply(q, wire, buf)
	g.Nonce = nonce
	g.Exchange = digest(buf)
	g.AnswerHash = digest([]byte(q.Ref))
	if g.Status != "pass" {
		t.Fatal(g)
	}
	path := dir + "/301-c1-delta.control"
	atomicRecord(path, g)
	check(os.WriteFile(path+".guest", buf, 0600))
	b := publicBlock{Width: 1, Seed: 301, Planned: 1, Seconds: 2, Attempts: []publicRow{{Task: "delta", Outcome: "infra", Service: 1, Validated: 2}}}
	atomicRecord(receiptName(dir, 301, 1), terminal{Seed: 301, Width: 1, Planned: 1, Drain: 3, Status: "completed", Controls: 1})
	finishBlock(dir, &b)
	if !b.Complete || b.Attempts[0].Outcome != "infra" {
		t.Fatal(b)
	}
}
func TestHistoricalDigest(t *testing.T) {
	a := []byte(`{"Version":"earlier","Blocks":[{"Seed":301}]}`)
	b := []byte(`{ "Blocks": [ { "Seed": 301 } ], "Version": "earlier"}`)
	if parsedID(a) != parsedID(b) || parsedID(a) != digest([]byte(`{"Blocks":[{"Seed":301}],"Version":"earlier"}`)) {
		t.Fatal("projection drift")
	}
}

func TestHoldoutReplyRequired(t *testing.T) {
	q := holdout(load("delta"))
	nonce := strings.Repeat("3", 32)
	wire := jobBytes(q, q.Ref, 7, nonce)
	var stdout []byte
	for _, c := range q.Cases {
		stdout = append(stdout, c.Want...)
		stdout = append(stdout, '\n')
	}
	buf := encode(map[string]any{"request": digest(wire), "code": 0, "timeout": false, "truncated": false, "start": 1.2, "seconds": .05, "stdout": stdout, "stderr": ""})
	g := reply(q, wire, buf)
	if g.Status != "pass" {
		t.Fatal(g)
	}
	g.Nonce, g.Exchange, g.AnswerHash, g.Lane = nonce, digest(buf), digest([]byte(q.Ref)), 7
	base := t.TempDir() + "/receipt"
	check(os.WriteFile(base+".guest", buf, 0600))
	good := holdEvidence{g, base}
	good.verify(q, q.Ref)
	for _, key := range []string{"status", "source", "counts", "reply", "lane", "missing"} {
		t.Run(key, func(t *testing.T) {
			h, src := good, q.Ref
			switch key {
			case "status":
				h.Status = "wrong"
			case "source":
				src += " "
			case "counts":
				h.Passed--
			case "reply":
				h.Exchange = "changed"
			case "lane":
				h.Lane = 0
			case "missing":
				h.base += ".absent"
			}
			defer func() {
				if recover() == nil {
					t.Fatal("changed holdout accepted")
				}
			}()
			h.verify(q, src)
		})
	}
}
