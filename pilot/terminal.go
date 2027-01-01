package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"time"
)

const protocol = "hosted-direct-v7"
const revisionVersion = "direct-recovery-v6-"
const reserve = 55 * time.Second // allow one grade, one reference and final persistence

// Each block has a receipt written only after all of its lanes drain.
// The only committed states are a stopped block or a verified completion.
// Failed or interrupted writes leave the private attempt files intact.
type terminal struct {
	Seed, Width, Planned int
	Status               string
	Drain                float64
	Controls             int
}

func atomicRecord(name string, value any) {
	f, e := os.CreateTemp(filepath.Dir(name), ".record-")
	check(e)
	defer os.Remove(f.Name())
	_, e = f.Write(encode(value))
	check(e)
	check(f.Sync())
	check(f.Close())
	check(os.Link(f.Name(), name))
}
func receiptName(root string, seed, w int) string {
	return fmt.Sprintf("%s/%d-c%d.terminal", root, seed, w)
}
func finishBlock(root string, b *publicBlock) {
	b.Status = "incomplete"
	b.Complete = false
	b.MeasuredPeak, b.AtWidth = occupancy(b.Attempts, b.Width)
	if b.MeasuredPeak > b.Width {
		panic("impossible width")
	}
	data, e := os.ReadFile(receiptName(root, b.Seed, b.Width))
	if os.IsNotExist(e) {
		return
	}
	check(e)
	var r terminal
	check(json.Unmarshal(data, &r))
	if r.Width != b.Width || r.Seed != b.Seed || r.Planned != b.Planned || r.Drain < b.Seconds || r.Drain <= 0 || !slices.Contains([]string{"completed", "budget", "deadline", "identity", "authorization", "control", "stopped"}, r.Status) {
		panic("bad block receipt")
	}
	b.Status = r.Status
	b.Drain = r.Drain
	if r.Status != "completed" {
		return
	}
	controls := 0
	for _, a := range b.Attempts {
		if a.OverBudget || a.Outcome == "identity" || fatalCode(a.HTTP) || fatalCode(a.StreamError) {
			panic("fatal attempt marked complete")
		}
		if a.Outcome != "infra" {
			continue
		}
		controls++
		t := load(a.Task)
		base := fmt.Sprintf("%s/%d-c%d-%s.control", root, b.Seed, b.Width, a.Task)
		var g grade
		check(json.Unmarshal([]byte(read(base)), &g))
		if g.Status != "pass" || g.Lane != a.Lane || verifySourceGrade(t, attempt{Lane: a.Lane, Grade: g}, base, t.Ref) != t.Ref {
			panic("unverified control")
		}
	}
	if controls != r.Controls || len(b.Attempts) != b.Planned {
		panic("incomplete terminal evidence")
	}
	b.Complete = true
}
func cutoff(ctx context.Context, now time.Time, cap time.Duration) (time.Duration, bool) {
	if ctx.Err() != nil {
		return 0, false
	}
	if end, ok := ctx.Deadline(); ok {
		cap = min(cap, end.Sub(now)-reserve)
	}
	return cap, cap > 0
}

// Never give one cell less time than another. Keep the 55 s guard for the
// last grade and a possible reference, even if a faster answer seems likely.
func fullOpportunity(ctx context.Context, now time.Time, allowance time.Duration) bool {
	actual, ok := cutoff(ctx, now, allowance)
	return ok && actual == allowance
}

func interruption(parent, request context.Context, reason string) string {
	switch reason {
	case "transport", "incomplete":
		if parent.Err() == context.DeadlineExceeded {
			return "stage_deadline"
		}
		if parent.Err() != nil {
			return "cancelled"
		}
		if request.Err() == context.DeadlineExceeded {
			return "request_timeout"
		}
	}
	return reason
}
