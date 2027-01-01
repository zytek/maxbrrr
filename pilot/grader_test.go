package main

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func TestTyped(t *testing.T) {
	for _, pair := range [][2]string{{`{"x":true}`, `{"x":1}`}, {`{}`, `null`}, {`["  "]`, `[" "]`}, {`{"a":1,"a":2}`, `{"a":2}`}, {`[] []`, `[]`}, {`1.0`, `1`}, {`9007199254740993`, `9007199254740992`}} {
		if same([]byte(pair[0]), []byte(pair[1])) {
			t.Fatal(pair)
		}
	}
	if !same([]byte(" \r\n"+`{"x":1,"y":"\u00e9"}`), []byte(`{"y":"é", "x":1}`)) {
		t.Fatal("equivalence")
	}
	if clean("\x60\x60\x60go\r\ncode\r\n\x60\x60\x60") != "code\r\n" {
		t.Fatal("fences")
	}
	for _, n := range allTasks {
		a, b := load(n), load(n)
		if a.ID != b.ID {
			t.Fatal(n)
		}
	}
}
func TestStream(t *testing.T) {
	const content = `data: {"model":"qwen/qwen4-35b-a3b","provider":"Featherless","choices":[{"index":0,"delta":{"content":"ok"},"finish_reason":"stop"}]}` + "\r\n\r\n"
	const trailer = `data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":1,"completion_tokens":9,"cost":0.001}}` + "\n\n"
	const end = "data: [DONE]\n\n"
	var a attempt
	if s, r := stream(strings.NewReader(content+trailer+end), &a, time.Now()); s != "ok" || r != "" || a.Usage == nil || a.Usage.Out != 9 {
		t.Fatal(s, r)
	}
	for _, bad := range []string{content, content + content + end, content + strings.Replace(trailer, "stop", "length", 1) + end, strings.Replace(content, "Featherless", "other", 1) + end} {
		if _, r := stream(strings.NewReader(bad), &attempt{}, time.Now()); r == "" {
			t.Fatal(bad)
		}
	}
}

func TestOccupancy(t *testing.T) {
	pairs := []publicRow{{Dispatch: 0, Service: 2}, {Dispatch: 1, Service: 2}, {Dispatch: 2, Service: 4}}
	peak, elapsed := occupancy(pairs, 2)
	if peak != 2 || elapsed != 2 {
		t.Fatalf("%d %v", peak, elapsed)
	}
	if peak, elapsed = occupancy(nil, 4); peak != 0 || elapsed != 0 {
		t.Fatal("empty")
	}
}
func TestAuditStable(t *testing.T) {
	for _, n := range allTasks {
		base := load(n)
		h := holdout(base)
		if h.ID == base.ID || h.ID != holdout(base).ID || len(h.Cases) < 12 {
			t.Fatal(n)
		}
	}
}

func TestDisjoint(t *testing.T) {
	for _, n := range allTasks {
		base := load(n)
		h := holdout(base)
		for _, a := range base.Cases {
			for _, b := range h.Cases {
				if same(a.Input, b.Input) {
					t.Errorf("overlap %s %s %s", n, a.Name, b.Name)
				}
			}
		}
	}
}
func TestCompleteSQLDetail(t *testing.T) {
	q := load("ledger")
	q.Cases = q.Cases[:3]
	got := caseDetails(q, []byte("[]\n{\"error\":\"steps\"}\n{\"error\":\"steps\"}\n"))
	if strings.Join(got, ",") != "pass,sql_budget,sql_budget" {
		t.Fatal(got)
	}
}

func TestPackingVerifier(t *testing.T) {
	input := []byte(`{"capacity":10,"sizes":[4,4,6,6]}`)
	for _, legal := range []string{"[[3,0],[2,1]]", "[[0,2],[1,3]]"} {
		if !packingOK(input, []byte(legal)) {
			t.Fatal(legal)
		}
	}
	for _, bad := range []string{"[[0,1],[2],[3]]", "[[0,2],[0,3]]", "[[null,2],[1,3]]", "[[0,1],[2,3]]", "[[]]", "null", "[]", "[[2,1],[3,4]]"} {
		if packingOK(input, []byte(bad)) {
			t.Fatal(bad)
		}
	}
	for _, c := range load("packing").Cases {
		if !packingOK(c.Input, c.Want) {
			t.Fatal(c.Name)
		}
	}
}
func TestCounterbalance(t *testing.T) {
	for _, mode := range []string{"core", "lowall"} {
		d := schedule(mode)
		for i := range 3 {
			var seen int
			for _, order := range d.Orders {
				seen |= order[i]
			}
			if seen != 7 {
				t.Fatal(mode)
			}
		}
	}
}

func TestEvidenceChecks(t *testing.T) {
	task := load("delta")
	if reply(task, []byte("x"), []byte(`{"code":0}`)).Status != "infra" {
		t.Fatal("incomplete reply")
	}
	var out []string
	for _, c := range task.Cases {
		out = append(out, string(c.Want))
	}
	body := strings.Join(out, "\r\n") + "\r\n"
	if score(task, []byte(body)).Status != "pass" || score(task, []byte(body+"\n")).Status != "format" {
		t.Fatal("NDJSON framing")
	}
}

func TestLoadGate(t *testing.T) {
	var waves []wave
	for i := range 40 {
		size := 4
		if i%4 == 1 || i%4 == 2 {
			size = 8
		}
		w := wave{Width: size, Wall: 1, Overlap: .05}
		for j := range size {
			w.Grades = append(w.Grades, grade{Status: "pass", Lane: j, Wall: .99})
		}
		waves = append(waves, w)
	}
	if !qualify(waves).Eligible {
		t.Fatal("healthy")
	}
	for i := range waves {
		if waves[i].Width == 8 {
			waves[i].Wall = 1.16
		}
	}
	if qualify(waves).Eligible {
		t.Fatal("slowdown")
	}
	for i := range waves {
		waves[i].Wall = 1
		for j := range waves[i].Grades {
			if j >= 4 {
				waves[i].Grades[j].Wall = .7
			}
		}
	}
	if qualify(waves).Eligible {
		t.Fatal("skew")
	}
	for i := range waves {
		for j := range waves[i].Grades {
			waves[i].Grades[j].Wall = .99
		}
	}
	waves[0].Overlap = 0
	if qualify(waves).Eligible {
		t.Fatal("no overlap")
	}
}

func TestMatchedAccounting(t *testing.T) {
	a, b := sample{}, sample{}
	for j, pair := range [][2]string{{"pass", "pass"}, {"pass", "wrong"}, {"compile", "pass"}, {"wrong", "compile"}, {"transport", "pass"}} {
		k := cell{j, "merge"}
		a[k] = publicRow{Outcome: pair[0]}
		b[k] = publicRow{Outcome: pair[1]}
	}
	if compareCells(a, b) != (comparison{1, 1, 1, 1, 1}) {
		t.Fatal("pair counts")
	}
	defer func() {
		if recover() == nil {
			t.Fatal("expected mismatch")
		}
	}()
	b[cell{1, "merge"}] = publicRow{RequestDigest: "different"}
	compareCells(a, b)
}

func TestStaticRepair(t *testing.T) {
	for _, name := range allTasks {
		q := load(name)
		q.Prior = "PRIOR"
		var body struct{ Messages []map[string]string }
		check(json.Unmarshal(payload(q, 1301, "high", 24576), &body))
		m := body.Messages
		if len(m) != 3 || m[0]["content"] != q.Prompt || m[1]["role"] != "assistant" || m[1]["content"] != "PRIOR" || m[2]["role"] != "user" || m[2]["content"] != revisionPrompt {
			t.Fatal(name)
		}
	}
	b := publicBlock{Attempts: []publicRow{{Outcome: "wrong", SourceFormat: "bare"}, {Outcome: "length", SourceFormat: "absent"}, {Outcome: "pass", SourceFormat: "bare"}, {Outcome: "infra", SourceFormat: "bare"}}}
	if len(selected(b)) != 1 {
		t.Fatal("eligibility")
	}
}
func TestSeeds(t *testing.T) {
	for _, name := range []string{"challenge", "challenge-low", "challenge5", "challenge5-low", "screen"} {
		p := schedule(name)
		n := 3
		if strings.Contains(name, "5") {
			n = 5
		}
		if len(p.Orders) != n {
			t.Fatal(name)
		}
		for range p.Orders {
			if p.RequestTime <= 0 || p.Limit == 0 {
				t.Fatal(name)
			}
		}
	}
}

func TestTrustedEnvelope(t *testing.T) {
	q := load("delta")
	w := jobBytes(q, "example", 0, strings.Repeat("a", 32))
	v := jobBytes(q, "example", 0, strings.Repeat("b", 32))
	b := string(encode(map[string]any{"request": digest(w), "code": 120, "timeout": false, "truncated": false, "start": 1.2, "seconds": .05, "stdout": "", "stderr": ""}))
	if reply(q, w, []byte(b)).Status != "compile" || reply(q, v, []byte(b)).Status != "infra" {
		t.Fatal("nonce mismatch")
	}
	for _, bad := range []string{
		strings.Replace(b, `"code":120`, `"code":120,"code":120`, 1),
		strings.Replace(b, `"code"`, `"Code"`, 1),
		strings.Replace(b, `"code":120`, `"code":null`, 1),
		strings.Replace(b, `"timeout":false`, `"timeout":true`, 1),
		strings.NewReplacer(`"truncated":false`, `"truncated":true`, `"code":120`, `"code":143`).Replace(b),
		b + b, b + string([]byte{0xff})} {
		if reply(q, w, []byte(bad)).Status != "infra" {
			t.Fatalf("invalid frame accepted %q", bad)
		}
	}
}

// Exhaust the small input domain for each checked-in window fixture. This
// path deliberately does not know how the optimized sweep represents gaps.
func TestWindowFixtures(t *testing.T) {
	for _, c := range load("algorithm").Cases {
		var in struct {
			Ticks, Width int
			Spans        [][3]int
		}
		check(json.Unmarshal(c.Input, &in))
		if in.Ticks > 1000 {
			continue
		}
		var best, first, count int
		for start := 0; start+in.Width <= in.Ticks; start++ {
			sum := 0
			for tick := start; tick < start+in.Width; tick++ {
				for _, s := range in.Spans {
					if s[0] <= tick && tick < s[1] {
						sum += s[2]
					}
				}
			}
			if start == 0 || sum > best {
				best = sum
				first = start
				count = 0
			}
			if sum == best {
				count++
			}
		}
		if !same(encode(map[string]int{"first": first, "score": best, "count": count}), c.Want) {
			t.Fatal(c.Name)
		}
	}
}

func TestStreamedError(t *testing.T) {
	for _, code := range []int{402, 502} {
		var a attempt
		frame := "data: " + string(encode(map[string]any{"error": map[string]any{"code": code, "message": "private"}})) + "\n\n"
		src, reason := stream(strings.NewReader(frame), &a, time.Now())
		if src != "" || reason != "provider_error" || a.StreamError != code || !unresolved(publicRow{Outcome: reason}) || fatalCode(code) != (code == 402) {
			t.Fatal(code)
		}
	}
}

func TestMixedWaves(t *testing.T) {
	seen := map[string]bool{}
	for _, name := range []string{"repair-packing-sql", "parser-simulation-sql"} {
		tasks := laneFixtures(name)
		for i := range 10 {
			sql := 0
			for slot := range 4 {
				idx := fixtureIndex(i, slot, len(tasks))
				if idx != fixtureIndex(i, slot+4, len(tasks)) || fixtureIndex(i, slot, 1) != 0 {
					t.Fatal("unpaired fixture")
				}
				if tasks[idx].SQL {
					sql++
				}
				seen[tasks[idx].Name] = true
			}
			if sql != 2 {
				t.Fatal(sql)
			}
		}
	}
	if len(seen) != 6 {
		t.Fatal(seen)
	}
}

func TestLargeRetryRecord(t *testing.T) {
	c := largeRetry()
	if len(c.Input) <= 65536 || len(c.Input) > 4<<20 {
		t.Fatal(len(c.Input))
	}
	var in struct {
		Size   int
		Chunks []struct {
			At   int
			Data []int
		}
	}
	var out struct {
		Bytes    []int
		Receipts []struct {
			OK   bool
			Next int
		}
	}
	check(json.Unmarshal(c.Input, &in))
	check(json.Unmarshal(c.Want, &out))
	if len(in.Chunks) > 500 || len(in.Chunks) != len(out.Receipts) || in.Size != len(out.Bytes) {
		t.Fatal("out of contract")
	}
	got := map[int]int{}
	for i, ch := range in.Chunks {
		for j, b := range ch.Data {
			x := ch.At + j
			prev, seen := got[x]
			if b < 0 || b > 255 || x < 0 || x >= in.Size || seen && prev != b || out.Bytes[x] != b {
				t.Fatal(i, x, b)
			}
			got[x] = b
		}
		next := 0
		for ; next < in.Size; next++ {
			if _, ok := got[next]; !ok {
				break
			}
		}
		if !out.Receipts[i].OK || out.Receipts[i].Next != next {
			t.Fatal(i, next)
		}
	}
	if len(got) != in.Size {
		t.Fatal("missing data")
	}
}
