package main

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func rejectPair(t *testing.T, f func()) {
	t.Helper()
	defer func() {
		if recover() == nil {
			t.Error("accepted invalid evidence")
		}
	}()
	f()
}
func pairFixtures(t *testing.T) (pairConfig, [2]localEndpoint) {
	t.Helper()
	c := pairConfig{Effort: "low"}
	var tasks []task
	for _, n := range schedule("standard").Names {
		tasks = append(tasks, load(n))
	}
	var ends [2]localEndpoint
	for i := range 2 {
		d, stop := localFixture(i, tasks)
		t.Cleanup(stop)
		c.Sides = append(c.Sides, d)
		ends[i] = connectLocal(t.Context(), d)
		t.Cleanup(ends[i].http.CloseIdleConnections)
	}
	c.validate()
	return c, ends
}
func TestLocalAdmission(t *testing.T) {
	c, ends := pairFixtures(t)
	d := c.Sides[0]
	for _, u := range []string{"http://127.0.0.1:99/v1?key=x", "http://user@127.0.0.1:99/v1", "http://remote:123/v1", c.Sides[1].URL} {
		c.Sides[0].URL = u
		rejectPair(t, c.validate)
	}
	c.Sides[0] = d
	c.Sides[0].Engine = "Infernix"
	rejectPair(t, c.validate)
	zero := 0.
	c.Sides[0].Dry = &zero
	c.validate()
	d.Model = "unexpected"
	rejectPair(t, func() { connectLocal(t.Context(), d) })
	data := localPayload(d, load("repair"), 301, schedule("standard"))
	if strings.Contains(string(data), "provider") || !strings.Contains(string(data), "chat_template_kwargs") {
		t.Fatal("wrong local request")
	}
	ends[0].Context = 10
	if _, why := ends[0].generate(t.Context(), data, "", time.Now(), time.Second, &attempt{}); why != "capacity" || !unresolved(publicRow{Outcome: why}) {
		t.Fatal(why)
	}
}
func TestPairInterruption(t *testing.T) {
	c, ends := pairFixtures(t)
	p := planPair("standard", c)
	p.Worker = digest(nil)
	if len(p.Blocks) != 19 || len(planPair("standard5", c).Blocks) != 31 || planPair("capability", c).Design.RequestTime != 900*time.Second {
		t.Fatal("unexpected treatment")
	}
	root := t.TempDir() + "/"
	atomicRecord(root+"plan", p)
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if executePair(ctx, root, p, 0, ends, nil) {
		t.Fatal("cancelled block completed")
	}
	s := readPair(root)
	if s.Complete || s.Blocks[0].Sides[0].Admitted != 0 || s.Blocks[0].Sides[1].Missing != 6 || s.Blocks[10].Sides[0].Planned != -1 || s.Totals[0].Widths != nil {
		t.Fatal("cancelled panel credited")
	}
	check(os.Rename(root+"000.drain", root+"001.drain"))
	rejectPair(t, func() { readPair(root) })
}
func TestPairRefillAndRotation(t *testing.T) {
	c, ends := pairFixtures(t)
	p := planPair("simulate", c)
	p.Worker = digest(nil)
	root := t.TempDir() + "/"
	atomicRecord(root+"plan", p)
	// No submitted program is run. Invent guest envelopes containing expected outputs.
	fake := func(q task, src string, lane int, base string) grade {
		nonce := strings.Repeat("a", 32)
		wire := jobBytes(q, src, lane, nonce)
		var out []byte
		for _, c := range q.Cases {
			out = append(out, c.Want...)
			out = append(out, '\n')
		}
		data := encode(map[string]any{"request": digest(wire), "code": 0, "start": 1, "seconds": .001, "timeout": false, "truncated": false, "stdout": out, "stderr": []byte{}})
		check(os.WriteFile(base+".guest", data, 0600))
		g := reply(q, wire, data)
		g.Nonce = nonce
		g.Lane = lane
		g.AnswerHash = digest([]byte(src))
		g.Exchange = digest(data)
		return g
	}
	for i := range 3 {
		if !executePair(t.Context(), root, p, i, ends, fake) {
			t.Fatal("fixture failed")
		}
	}
	s := readPair(root)
	for i := 1; i < 3; i++ {
		b := s.Blocks[i]
		for side, v := range b.Sides {
			if v.Audited != 6 || v.MissingUsage != 6 || v.OutputTokensPerSecond != nil || v.FullWidth <= 0 {
				t.Fatalf("bad side %d, passes %d", side, v.Audited)
			}
			for _, r := range v.Rows {
				if r.Lane/4 != side^b.Swap {
					t.Fatal("wrong group")
				}
			}
		}
	}
	if s.Complete || s.Gate != nil {
		t.Fatal("early qualification")
	}
	check(os.WriteFile(root+"001-0-repair.done", []byte("{}"), 0600))
	rejectPair(t, func() { readPair(root) })
}
func TestPolicyRates(t *testing.T) {
	s := pairSummary{Complete: true, Profile: "standard"}
	for _, w := range []int{1, 2, 4} {
		b := blockResult{Complete: true, TimingComparable: true, blockPlan: blockPlan{Width: w, Kind: "first", Seed: 301}}
		b.Sides[0] = sideResult{Planned: 2, Audited: 1, Drain: 20, Rows: []pairCell{{Task: "one", Format: "fenced", Outcome: "pass", Audit: "pass"}, {Task: "two", Outcome: "wrong", Audit: "wrong"}}}
		s.Blocks = append(s.Blocks, b)
		if w == 1 {
			b.Kind = "repeat"
			s.Blocks = append(s.Blocks, b)
		}
		b.Kind = "static"
		b.Seed += 1000
		b.Sides[0] = sideResult{Planned: 1, Audited: 1, BareAudited: 1, Drain: 10, Rows: []pairCell{{Task: "two", Format: "bare", Outcome: "pass", Audit: "pass"}}}
		s.Blocks = append(s.Blocks, b)
	}
	assessTiming(&s)
	totals := summarizeSide(s, 0)
	r := totals.Widths[1]
	if *r.AuditedPerHour != 180 || *r.BarePerHour != 0 || *r.EventualPerHour != 240 || *r.EventualBarePerHour != 120 || r.EventualVsSerial.Both != 2 || totals.RepeatVsSerial.Both != 1 {
		t.Fatalf("bad policy %+v", r)
	}
}

func TestLateAdmissionDrainsPeers(t *testing.T) {
	c, ends := pairFixtures(t)
	p := planPair("standard", c)
	p.Blocks[0].Width = 1
	root := t.TempDir() + "/"
	// Allow only the first two admissions regardless of host race-test speed.
	var count atomic.Int32
	admit := func(context.Context) bool { return count.Add(1) <= 2 }
	fake := func(q task, src string, lane int, base string) grade {
		time.Sleep(40 * time.Millisecond)
		return grade{Status: "pass"}
	}
	if dispatchBlock(t.Context(), root, p, 0, ends, fake, admit) {
		t.Fatal("admitted past cutoff")
	}
	var receipt pairDrain
	readRecord(root+"000.drain", &receipt)
	if receipt.Reason != "deadline" {
		t.Fatal(receipt)
	}
	for side := range 2 {
		var row pairCell
		readRecord(cellPath(root, 0, side, p.Design.Names[0])+".done", &row)
		if row.Outcome != "pass" || row.Audit != "pass" || exists(cellPath(root, 0, side, p.Design.Names[1])+".request") {
			t.Fatal("lost admitted work or refilled after cutoff")
		}
	}
}
func TestEachWidthRotates(t *testing.T) {
	for _, effort := range []string{"low", "high"} {
		p := planPair("standard", pairConfig{Effort: effort})
		groups := map[int]int{}
		for _, b := range p.Blocks {
			if b.Kind == "first" {
				groups[b.Width] |= 1 << b.Swap
			}
		}
		for _, w := range []int{1, 2, 4} {
			if groups[w] != 3 {
				t.Fatal(w, effort)
			}
		}
	}
}
func TestNonComparableRates(t *testing.T) {
	s := pairSummary{Complete: true, Profile: "standard"}
	for _, w := range []int{1, 2, 4} {
		b := blockResult{blockPlan: blockPlan{Width: w, Kind: "first", Mask: 3}, Complete: true, TimingComparable: w != 4}
		b.Sides[0].Drain = 1
		s.Blocks = append(s.Blocks, b)
	}
	assessTiming(&s)
	if s.TimingEligible || summarizeSide(s, 0).Widths[2].AuditedPerHour != nil {
		t.Fatal("promoted failed timing")
	}
	s.Blocks[2].TimingComparable = true
	s.Complete = false
	s.Blocks = append(s.Blocks, blockResult{blockPlan: blockPlan{Kind: "static", Width: 4}})
	assessTiming(&s)
	r := summarizeSide(s, 0).Widths[2]
	if !s.FirstComplete || r.AuditedPerHour == nil || r.EventualPerHour != nil || r.EventualVsSerial != nil {
		t.Fatal("incorrect partial recovery")
	}
}
func TestLocalReasoningAndLimits(t *testing.T) {
	for _, conflict := range []bool{false, true} {
		delta := map[string]string{"reasoning_content": "think"}
		if conflict {
			delta["reasoning"] = "contradiction"
		}
		wire := "data: " + string(encode(map[string]any{"model": "test", "choices": []any{map[string]any{"index": 0, "delta": delta}}})) + "\n"
		var a attempt
		_, reason := streamFor(strings.NewReader(wire), &a, time.Now(), "test")
		if conflict && reason != "protocol" || !conflict && (reason != "incomplete" || a.First == nil || a.Visible != nil) {
			t.Fatal(reason)
		}
	}
	if !exceeds(&usage{Out: 30000}, 24576) || exceeds(nil, 24576) || exceeds(&usage{Out: 24576}, 24576) {
		t.Fatal("budget guard")
	}
}
func TestBindingAndSelectiveReplay(t *testing.T) {
	a := pairSummary{Profile: "standard", TimingEligible: true}
	b := pairSummary{Profile: "check", TimingEligible: true, Gate: &dualGate{Eligible: true, WorkMatched: true}}
	if !bindCheck(a, b).HardwareTimingEligible {
		t.Fatal("failed match")
	}
	b.Gate.WorkMatched = false
	if bindCheck(a, b).HardwareTimingEligible {
		t.Fatal("unmatched work qualified")
	}
	b.Worker = "other"
	rejectPair(t, func() { bindCheck(a, b) })
	q := load("parser")
	h := holdout(q)
	p := publicReport{Effort: "low", Limit: 24576}
	r := publicRow{SourceFormat: "bare", RequestDigest: digest(payload(q, 301, p.Effort, p.Limit)), TaskDigest: q.ID, AuditDigest: h.ID}
	if regradeAction(r, q, h, 301, p) != "unchanged" {
		t.Fatal("unneeded rerun")
	}
	h.ID = "changed"
	if regradeAction(r, q, h, 301, p) != "regrade" {
		t.Fatal("missed holdout drift")
	}
	q.Prompt += " more"
	if regradeAction(r, q, h, 301, p) != "prompt-changed" {
		t.Fatal("silent prompt substitution")
	}
}
func TestRangeAndPortAliases(t *testing.T) {
	c, _ := pairFixtures(t)
	for _, port := range []string{"08000", "0", "65536"} {
		c.Sides[0].URL = "http://127.0.0.1:" + port + "/v1"
		rejectPair(t, c.validate)
	}
	makeRow := func(n int) pairCell { return pairCell{Usage: &usage{In: 100, Out: n}} }
	a, b, c1 := makeRow(1000), makeRow(960), makeRow(1050)
	if !matchedVolume(a, b) || !matchedVolume(a, c1) || matchedVolume(b, c1) {
		t.Fatal("range tolerance")
	}
	v := 10
	a.Usage.Prompt.Cached = &v
	if matchedVolume(a, b) {
		t.Fatal("inconsistent cache evidence")
	}
	var u usage
	readBytes := encode(a.Usage)
	check(json.Unmarshal(readBytes, &u))
	if u.Prompt.Cached == nil || *u.Prompt.Cached != 10 {
		t.Fatal("lost cache evidence")
	}
}
