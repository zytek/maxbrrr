package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"slices"
	"strings"
)

// report is an allowlist. No response text, file names, exception strings,
// provider-supplied identifiers, or grader stderr belong in this projection.
type publicRow struct {
	Task, TaskDigest, RequestDigest, Outcome string
	SourceFormat                             string
	CaseStatus                               []string
	Lane, HTTP, Checks, Passed               int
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
	Seconds, AtWidth                                          float64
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
func audited(path string) map[string]grade {
	result := map[string]grade{}
	if path == "" {
		return result
	}
	f, e := os.Open(path)
	check(e)
	defer f.Close()
	s := bufio.NewScanner(f)
	for s.Scan() {
		var row []json.RawMessage
		check(json.Unmarshal(s.Bytes(), &row))
		if len(row) != 4 {
			panic("bad audit")
		}
		var n, source, id string
		var g grade
		check(json.Unmarshal(row[0], &n))
		check(json.Unmarshal(row[1], &source))
		check(json.Unmarshal(row[2], &id))
		check(json.Unmarshal(row[3], &g))
		if !slices.Contains(panel, n) || holdout(load(n)).ID != id {
			panic("audit drift")
		}
		if source == "reference" {
			if g.Status != "pass" {
				panic("invalid reference")
			}
			result[n] = g
			continue
		}
		if _, ok := result[source]; ok || result[n].Status != "pass" || !strings.HasSuffix(source, "-"+n+".json") {
			panic("invalid audit")
		}
		result[source] = g
	}
	check(s.Err())
	return result
}
func knownStatus(s string) bool {
	return slices.Contains(strings.Fields("wrong pass query sql_budget format timeout overflow compile runtime infra transport identity incomplete length protocol http absent"), s)
}
func row(t task, a attempt, root, base string, audits map[string]grade) publicRow {
	g := a.Grade
	if a.Version != "hosted-direct-v2" || a.ID != t.ID || a.Request != digest(payload(t, a.Seed, a.Effort)) || a.Request != digest([]byte(read("../.local/v2/"+root+"/"+strings.TrimSuffix(base, ".json")+".request"))) || !knownStatus(g.Status) || a.Lane < 0 || a.Lane >= a.Width || a.Dispatch < 0 || a.Service < 0 || a.End+1e-6 < a.Dispatch+a.Service+g.Wall || g.Total != len(t.Cases) || g.Passed < 0 || g.Passed > g.Total || g.Status == "pass" && (!a.Model || !a.Provider || g.Passed != g.Total) {
		panic("invalid attempt")
	}
	r := publicRow{Task: t.Name, TaskDigest: t.ID, RequestDigest: a.Request, Outcome: g.Status, Lane: a.Lane, HTTP: a.HTTP, Checks: g.Total, Passed: g.Passed, Dispatch: a.Dispatch, Service: a.Service, Validated: a.End, Grading: g.Wall, First: a.First, Visible: a.Visible, Model: a.Model, Provider: a.Provider, Usage: a.Usage, Audit: "pending"}
	prefix := "../.local/v2/" + root + "/" + strings.TrimSuffix(base, ".json")
	r.SourceFormat = "absent"
	if data, err := os.ReadFile(prefix + ".answer"); err == nil {
		r.SourceFormat = "bare"
		if clean(string(data)) != strings.TrimSpace(string(data)) {
			r.SourceFormat = "fenced"
		}
	} else if !os.IsNotExist(err) {
		panic(err)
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
		if !knownStatus(h.Status) || h.Total != len(ht.Cases) || h.Passed < 0 || h.Passed > h.Total || h.Status == "pass" && h.Passed != h.Total {
			panic("invalid audit grade")
		}
		r.AuditDigest, r.Audit, r.AuditPassed, r.AuditChecks = ht.ID, h.Status, h.Passed, h.Total
	}
	return r
}
func report(root, audit string) publicReport {
	if filepath.Base(root) != root || strings.HasPrefix(root, ".") {
		panic("expected private run ID")
	}
	p := publicReport{Protocol: "hosted-direct-v2", Model: canonical, Route: "featherless/bf16", Effort: "high", Limit: 24576}
	orders := [][]int{{1, 2, 4}, {2, 4, 1}, {4, 1, 2}}
	names := panel
	first := 201
	if strings.HasSuffix(root, "-screen") {
		orders = [][]int{{1}}
		names = panel[:4]
		first = 200
		p.Limit = 12288
	} else if strings.HasSuffix(root, "-low") {
		orders = [][]int{{4, 2, 1}}
		p.Effort = "low"
	} else if !strings.HasSuffix(root, "-core") {
		panic("expected screen or core")
	}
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
				if a.Effort != p.Effort || a.Name != n || a.Seed != b.Seed || a.Width != w {
					panic("cell mismatch")
				}
				r := row(ts[n], a, root, name, audits)
				b.Attempts = append(b.Attempts, r)
				b.Seconds = math.Max(b.Seconds, r.Validated)
				if r.Outcome == "pass" {
					b.Delivered++
				}
				if slices.Contains(strings.Fields("infra transport identity incomplete protocol http"), r.Outcome) {
					b.Unresolved++
				}
			}
			b.MeasuredPeak, b.AtWidth = occupancy(b.Attempts, w)
			if b.MeasuredPeak > w {
				panic("impossible width")
			}
			b.Complete = len(b.Attempts) == b.Planned
			p.Blocks = append(p.Blocks, b)
		}
	}
	return p
}

// Per-case diagnostics continue after the first SQL exception. The original
// Passed counter and whole-task outcome remain as recorded.
func caseDetails(t task, out []byte) []string {
	lines := bytes.Split(bytes.TrimSpace(out), []byte("\n"))
	if len(lines) != len(t.Cases) {
		panic("missing output")
	}
	var result []string
	for i, c := range t.Cases {
		status := "wrong"
		var problem struct{ Error string }
		switch {
		case same(lines[i], c.Want):
			status = "pass"
		case !valid(lines[i]):
			status = "format"
		case t.SQL && json.Unmarshal(lines[i], &problem) == nil && problem.Error != "":
			status = "query"
			if problem.Error == "steps" {
				status = "sql_budget"
			}
		}
		result = append(result, status)
	}
	return result
}
