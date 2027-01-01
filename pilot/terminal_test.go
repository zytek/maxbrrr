package main

import (
	"context"
	"io"
	"math"
	"maxbrrr/pilot/internal/routecheck"
	"net/http"
	"os"
	"strings"
	"testing"
	"testing/iotest"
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

func TestDeadlineEvidence(t *testing.T) {
	now := time.Now()
	parent, stop := context.WithDeadline(context.Background(), now.Add(reserve+90*time.Second))
	defer stop()
	if !fullOpportunity(parent, now, 90*time.Second) || fullOpportunity(parent, now.Add(time.Nanosecond), 90*time.Second) {
		t.Fatal("shortened request admitted")
	}
	request, cancel := context.WithDeadline(parent, now.Add(-time.Second))
	defer cancel()
	for _, reason := range []string{"transport", "incomplete"} {
		if interruption(parent, parent, reason) != reason || interruption(parent, request, reason) != "request_timeout" || interruption(request, request, reason) != "stage_deadline" {
			t.Fatal(reason)
		}
	}
	if interruption(parent, request, "http") != "http" || interruption(parent, request, "") != "" {
		t.Fatal("terminal outcome changed")
	}
	stop()
	if interruption(parent, request, "transport") != "cancelled" {
		t.Fatal("incorrect cancellation")
	}
	for _, s := range []string{"request_timeout", "stage_deadline", "cancelled"} {
		if !knownStatus(s) || !unresolved(publicRow{Outcome: s}) {
			t.Fatal(s)
		}
	}
}

type offlineTransport struct{}

func (offlineTransport) RoundTrip(*http.Request) (*http.Response, error) {
	return nil, context.Canceled
}

func TestShortStageDoesNotDispatch(t *testing.T) {
	previous := client
	client = &http.Client{Transport: offlineTransport{}}
	defer func() { client = previous }()
	root := t.TempDir()
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	defer func() {
		if recover() == nil {
			t.Fatal("partial stage marked as complete")
		}
		files, e := os.ReadDir(root)
		check(e)
		if len(files) != 1 || files[0].Name() != "301-c1.terminal" {
			t.Fatal("unexpected output", files)
		}
		b := publicBlock{Seed: 301, Width: 1, Planned: 1}
		finishBlock(root, &b)
		if b.Status != "deadline" || b.Complete {
			t.Fatal(b)
		}
	}()
	runBlock(ctx, root, []task{{Name: "delta"}}, 301, 1, schedule("standard"))
}

func TestPartialDeadlineFrame(t *testing.T) {
	broken := "data: {\"model\":"
	if _, status := stream(io.MultiReader(strings.NewReader(broken), iotest.ErrReader(context.DeadlineExceeded)), &attempt{}, time.Now()); status != "incomplete" {
		t.Fatal(status)
	}
	if _, status := stream(strings.NewReader(broken+"\n"), &attempt{}, time.Now()); status != "protocol" {
		t.Fatal(status)
	}
}

type observeDeadline struct{ deadline time.Time }

func (o *observeDeadline) RoundTrip(req *http.Request) (*http.Response, error) {
	o.deadline, _ = req.Context().Deadline()
	return nil, context.Canceled
}
func TestDeadlineMatchesDispatch(t *testing.T) {
	previous := client
	mock := &observeDeadline{}
	client = &http.Client{Transport: mock}
	defer func() { client = previous }()
	zero := time.Now()
	a := attempt{AllowanceSeconds: 90}
	_, reason := dispatch(context.WithValue(context.Background(), windowKey{}, routecheck.Window(65536)), payload(task{Prompt: "x"}, 1, "low", 1), &a, t.TempDir()+"/request", zero, nil)
	if reason != "transport" || math.Abs(mock.deadline.Sub(zero).Seconds()-a.Dispatch-90) > 1e-8 {
		t.Fatal(reason, mock.deadline, a.Dispatch)
	}
	mock.deadline = time.Time{}
	ctx, stop := context.WithTimeout(context.WithValue(context.Background(), windowKey{}, routecheck.Window(65536)), time.Second)
	defer stop()
	a = attempt{AllowanceSeconds: 90}
	_, reason = dispatch(ctx, payload(task{Prompt: "x"}, 1, "low", 1), &a, t.TempDir()+"/request", zero, nil)
	if reason != "stage_deadline" || a.Dispatch != 0 || !mock.deadline.IsZero() {
		t.Fatal("late dispatch", reason)
	}
}

func TestTruncatedFrameNotComparableOnReplay(t *testing.T) {
	partial := "data: {\"model\":"
	_, live := stream(io.MultiReader(strings.NewReader(partial), iotest.ErrReader(io.ErrUnexpectedEOF)), &attempt{}, time.Now())
	_, saved := stream(strings.NewReader(partial), &attempt{}, time.Now())
	if live != "incomplete" || saved != "protocol" || !unrepeatableRead(live) || unrepeatableRead(saved) {
		t.Fatal(live, saved)
	}
}
