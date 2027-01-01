package main

import "testing"

func TestRetrySelection(t *testing.T) {
	tsk := load("parser")
	r := publicRow{Task: tsk.Name, TaskDigest: tsk.ID, RequestDigest: digest(payload(tsk, 301, "low", 24576)), Outcome: "http", HTTP: 429, SourceFormat: "absent"}
	for _, code := range []int{0, 200, 400, 401, 402, 403, 404, 429, 500, 503} {
		x := r
		x.HTTP = code
		if rejected(x) != (code == 429) {
			t.Fatal(code)
		}
	}
	x := r
	x.Usage = &usage{}
	if rejected(x) {
		t.Fatal("already metered")
	}
	x = r
	x.Outcome = "request_timeout"
	if rejected(x) {
		t.Fatal("timeout")
	}
	x = r
	x.SourceFormat = "bare"
	if rejected(x) {
		t.Fatal("received source")
	}
	p := campaignProjection{Direct: publicReport{Effort: "low", Limit: 24576, Blocks: []publicBlock{{Seed: 301, Width: 2, Planned: 2, Attempts: []publicRow{r, x}}}}}
	groups := retryInputs(p, "")
	if len(groups) != 1 || len(groups[0].tasks) != 1 || groups[0].seed != 301 || groups[0].width != 2 || groups[0].tasks[0].ID != tsk.ID {
		t.Fatal("retry eligibility")
	}
	p.Direct.Effort = "high"
	defer func() {
		if recover() == nil {
			t.Fatal("changed request accepted")
		}
	}()
	retryInputs(p, "")
}

func TestRetryAnswers(t *testing.T) {
	reject := publicRow{Task: "parser", Outcome: "http", HTTP: 429, SourceFormat: "absent"}
	miss := publicRow{Task: "ledger", Outcome: "wrong", SourceFormat: "bare", Audit: "wrong"}
	pass := publicRow{Task: "parser", Outcome: "pass", Audit: "pass", SourceFormat: "bare"}
	rev := reject
	rev.Task = "ledger"
	p := campaignProjection{Direct: publicReport{Blocks: []publicBlock{{Seed: 301, Width: 4, Planned: 2, Attempts: []publicRow{miss, reject}}}}, Static: publicReport{Blocks: []publicBlock{{Seed: 1301, Width: 4, Attempts: []publicRow{rev}}}}}
	after := pass
	after.Task = "ledger"
	waves := []retryWave{
		{"direct", 1, publicBlock{Seed: 301, Width: 4, Attempts: []publicRow{reject}}},
		{"direct", 2, publicBlock{Seed: 301, Width: 4, Attempts: []publicRow{pass}}},
		{"static", 1, publicBlock{Seed: 1301, Width: 4, Attempts: []publicRow{after}}},
	}
	if d := retryScores(p, waves[:1]); d.FirstResolved != 1 || d.Unresolved != 2 || d.EventualAudited != 0 {
		t.Fatal(d)
	}
	if d := retryScores(p, waves); d != (retryCounts{2, 2, 1, 1, 1, 2, 0}) {
		t.Fatal(d)
	}
	waves[1].Block.Attempts[0].Audit = "wrong"
	if d := retryScores(p, waves); d.EventualAudited != 1 || d.Unresolved != 0 {
		t.Fatal(d)
	}
	waves[1].Block.Attempts[0] = publicRow{Task: "parser", Outcome: "compile", SourceFormat: "bare", Audit: "compile"}
	waves = append(waves, retryWave{"new-static", 1, publicBlock{Seed: 1301, Width: 4, Attempts: []publicRow{pass}}})
	if d := retryScores(p, waves); d != (retryCounts{2, 2, 0, 2, 2, 2, 0}) {
		t.Fatal(d)
	}
	defer func() {
		if recover() == nil {
			t.Fatal("duplicate retry counted")
		}
	}()
	retryScores(p, append(waves, waves[1]))
}
