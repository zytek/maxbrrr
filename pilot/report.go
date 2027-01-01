package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"time"
)

// report is an allowlist. No response text, file names, exception strings,
// provider-supplied identifiers, or grader stderr belong in this projection.
type publicRow struct {
	OverBudget                               bool `json:",omitempty"`
	Task, TaskDigest, RequestDigest, Outcome string
	AllowanceSeconds                         int `json:",omitempty"`
	SourceFormat                             string
	CaseStatus                               []string
	Lane, HTTP, StreamError, Checks, Passed  int
	Dispatch, Service, Validated, Grading    float64
	First, Visible                           *float64
	Model, Provider                          bool
	Usage                                    *usage
	AuditDigest, Audit                       string
	AuditPassed, AuditChecks                 int
}
type publicBlock struct {
	Seed, Width, Planned, Delivered, Unresolved, MeasuredPeak int
	Complete                                                  bool
	Status                                                    string
	Drain, Seconds, AtWidth                                   float64
	Attempts                                                  []publicRow
}
type publicReport struct {
	Protocol, Model, Route, Effort string
	Limit                          int
	Blocks                         []publicBlock
}
type edge struct {
	at     float64
	change int
}

func occupancy(rows []publicRow, width int) (int, float64) {
	var events []edge
	for _, r := range rows {
		events = append(events, edge{r.Dispatch, 1}, edge{r.Dispatch + r.Service, -1})
	}
	slices.SortFunc(events, func(a, b edge) int {
		if a.at < b.at {
			return -1
		}
		if a.at > b.at {
			return 1
		}
		return a.change - b.change
	})
	n, peak := 0, 0
	prev, total := 0., 0.
	for _, e := range events {
		if n == width {
			total += e.at - prev
		}
		n += e.change
		peak = max(peak, n)
		prev = e.at
	}
	return peak, total
}

type holdEvidence struct {
	grade
	base string
}

func (g holdEvidence) verify(h task, source string) {
	if g.Status == "infra" || g.Status == "absent" {
		panic("missing holdout evidence")
	}
	verifySourceGrade(h, attempt{Lane: 7, Grade: g.grade}, g.base, source)
}
func audited(path string) map[string]holdEvidence { return auditSubset(path, nil) }
func auditSubset(path string, keep map[string]bool) map[string]holdEvidence {
	result := map[string]holdEvidence{}
	if path == "" {
		return result
	}
	f, e := os.Open(path)
	check(e)
	defer f.Close()
	s := bufio.NewScanner(f)
	var ticket string
	index := 0
	for s.Scan() {
		var row []json.RawMessage
		check(json.Unmarshal(s.Bytes(), &row))
		if len(row) != 5 {
			panic("bad audit")
		}
		var n, source, id, dir string
		var g grade
		check(json.Unmarshal(row[0], &n))
		check(json.Unmarshal(row[1], &source))
		check(json.Unmarshal(row[2], &id))
		check(json.Unmarshal(row[3], &g))
		check(json.Unmarshal(row[4], &dir))
		if !strings.HasPrefix(dir, "hold-") || filepath.Base(dir) != dir || ticket != "" && ticket != dir {
			panic("invalid holdout receipt")
		}
		ticket = dir
		proof := holdEvidence{g, filepath.Join("../.local/v2", dir, fmt.Sprint(index))}
		index++
		if keep != nil && !keep[n] {
			continue
		}
		if !slices.Contains(allTasks, n) || holdout(load(n)).ID != id {
			panic("audit drift")
		}
		if source == "reference" {
			if g.Status != "pass" || result[n].Status != "" {
				panic("invalid reference")
			}
			t := load(n)
			proof.verify(holdout(t), t.Ref)
			result[n] = proof
			continue
		}
		if _, ok := result[source]; ok || result[n].Status != "pass" || !strings.HasSuffix(source, "-"+n+".json") {
			panic("invalid audit")
		}
		result[source] = proof
	}
	check(s.Err())
	return result
}
func knownStatus(s string) bool {
	return slices.Contains(strings.Fields("wrong pass query sql_budget format timeout overflow compile runtime infra transport identity incomplete request_timeout cancelled stage_deadline length protocol provider_error http capacity absent"), s)
}
func row(t task, a attempt, root, base string, audits map[string]holdEvidence) publicRow {
	g := a.Grade
	if a.Version != protocol || a.ID != t.ID || a.Request != digest(payload(t, a.Seed, a.Effort, a.Limit)) || a.Request != digest([]byte(read("../.local/v2/"+root+"/"+strings.TrimSuffix(base, ".json")+".request"))) || !knownStatus(g.Status) || a.Lane < 0 || a.Lane >= a.Width || a.Dispatch < 0 || a.Service < 0 || a.End+1e-6 < a.Dispatch+a.Service+g.Wall || g.Total != len(t.Cases) || g.Passed < 0 || g.Passed > g.Total || g.Status == "pass" && (!a.Model || !a.Provider || g.Passed != g.Total) {
		panic("invalid attempt")
	}
	r := publicRow{OverBudget: exceeds(a.Usage, a.Limit), Task: t.Name, AllowanceSeconds: a.AllowanceSeconds, TaskDigest: t.ID, RequestDigest: a.Request, Outcome: g.Status, Lane: a.Lane, HTTP: a.HTTP, StreamError: a.StreamError, Checks: g.Total, Passed: g.Passed, Dispatch: a.Dispatch, Service: a.Service, Validated: a.End, Grading: g.Wall, First: a.First, Visible: a.Visible, Model: a.Model, Provider: a.Provider, Usage: a.Usage, Audit: "pending"}
	prefix := "../.local/v2/" + root + "/" + strings.TrimSuffix(base, ".json")
	r.SourceFormat = "absent"
	if g.AnswerHash != "" {
		data := verifyGrade(t, a, prefix)
		var checkStream attempt
		text, reason := stream(bytes.NewReader([]byte(read(prefix+".stream"))), &checkStream, time.Now())
		if reason != "" || text != data || a.HTTP != 200 || a.Model != checkStream.Model || a.Provider != checkStream.Provider || !reflect.DeepEqual(a.Usage, checkStream.Usage) {
			panic("provider evidence mismatch")
		}
		r.SourceFormat = "bare"
		if clean(data) != strings.TrimSpace(data) {
			r.SourceFormat = "fenced"
		}
	} else if !slices.Contains(strings.Fields("transport identity incomplete request_timeout cancelled stage_deadline length protocol provider_error http"), g.Status) {
		panic("missing answer digest")
	}
	if slices.Contains([]string{"pass", "wrong", "query", "sql_budget"}, g.Status) {
		var guest struct{ Stdout []byte }
		check(json.Unmarshal([]byte(read(prefix+".guest")), &guest))
		r.CaseStatus = caseDetails(t, guest.Stdout)
		if g.Status == "pass" && slices.ContainsFunc(r.CaseStatus, func(x string) bool { return x != "pass" }) {
			panic("primary disagreement")
		}
	}
	if h, ok := audits[root+"/"+base]; ok {
		ht := holdout(t)
		if g.AnswerHash == "" {
			if !reflect.DeepEqual(h.grade, grade{Status: "absent", Total: len(ht.Cases)}) {
				panic("invalid absent grade")
			}
		} else {
			h.verify(ht, read(prefix+".answer"))
		}
		r.AuditDigest, r.Audit, r.AuditPassed, r.AuditChecks = ht.ID, h.Status, h.Passed, h.Total
	}
	return r
}
func report(root, audit string) publicReport {
	if filepath.Base(root) != root || strings.HasPrefix(root, ".") {
		panic("expected private run ID")
	}
	if strings.HasSuffix(root, "-static") || strings.HasSuffix(root, "-fresh") {
		return recoveryReport(root, audit)
	}
	plan := schedule(seriesMode(root))
	p := publicReport{Protocol: protocol, Model: canonical, Route: "featherless/bf16", Effort: plan.Effort, Limit: plan.Limit}
	orders, names, first := plan.Orders, plan.Names, plan.First
	audits := audited(audit)
	ts := map[string]task{}
	for _, n := range names {
		ts[n] = load(n)
	}
	for j, widths := range orders {
		for _, w := range widths {
			b := publicBlock{Seed: j + first, Width: w, Planned: len(names)}
			for _, n := range names {
				name := fmt.Sprintf("%d-c%d-%s.json", b.Seed, w, n)
				data, e := os.ReadFile("../.local/v2/" + root + "/" + name)
				if os.IsNotExist(e) {
					continue
				}
				check(e)
				var a attempt
				check(json.Unmarshal(data, &a))
				if a.Effort == "" {
					a.Effort = "high"
				}
				if a.AllowanceSeconds != int(plan.RequestTime/time.Second) || a.Limit != p.Limit || a.Effort != p.Effort || a.Name != n || a.Seed != b.Seed || a.Width != w {
					panic("cell mismatch")
				}
				r := row(ts[n], a, root, name, audits)
				b.Attempts = append(b.Attempts, r)
				b.Seconds = math.Max(b.Seconds, r.Validated)
				if r.Outcome == "pass" {
					b.Delivered++
				}
				if unresolved(r) {
					b.Unresolved++
				}
			}
			finishBlock("../.local/v2/"+root, &b)
			p.Blocks = append(p.Blocks, b)
		}
	}
	return p
}

// Per-case diagnostics continue after the first SQL exception. The original
// Passed counter and whole-task outcome remain as recorded.
func caseDetails(t task, out []byte) []string {
	lines := bytes.Split(bytes.TrimSuffix(out, []byte("\n")), []byte("\n"))
	if len(lines) != len(t.Cases) {
		panic("missing output")
	}
	var result []string
	for i, c := range t.Cases {
		result = append(result, caseGrade(t, c, lines[i]))
	}
	return result
}
