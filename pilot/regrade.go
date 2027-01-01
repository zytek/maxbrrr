package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

// Regrade complete direct panels that the frozen reader already verified.
// Cross-check each private submission, stream and exchange against that
// run. Never patch the original evidence or send another model request.
type recheck struct {
	Action                                                             string
	Seed, Width                                                        int
	Task, Original, OriginalAudit, Now, Audit, TaskDigest, AuditDigest string
	GradeSeconds, AuditSeconds                                         float64
}

func originalSource(root string, p publicReport, b publicBlock, r publicRow, t task) (string, bool) {
	prefix := fmt.Sprintf("../.local/v2/%s/%d-c%d-%s", root, b.Seed, b.Width, r.Task)
	var a attempt
	check(json.Unmarshal([]byte(read(prefix+".json")), &a))
	want := payload(t, b.Seed, p.Effort, p.Limit)
	if a.AllowanceSeconds != r.AllowanceSeconds || a.Version != p.Protocol || a.Width != b.Width || a.Seed != b.Seed || a.Name != t.Name || a.ID != r.TaskDigest || a.Request != r.RequestDigest || a.Request != digest(want) || read(prefix+".request") != string(want) || a.Grade.Status != r.Outcome || a.Grade.Passed != r.Passed || a.Grade.Total != r.Checks || a.Lane != r.Lane || a.Effort != p.Effort || a.End != r.Validated {
		panic("different source panel")
	}
	if r.SourceFormat == "absent" {
		if a.Grade.AnswerHash != "" || r.Outcome == "pass" {
			panic("missing submission")
		}
		return "", false
	}
	src := read(prefix + ".answer")
	var streamAttempt attempt
	got, reason := stream(bytes.NewReader([]byte(read(prefix+".stream"))), &streamAttempt, time.Now())
	if got != src || reason != "" || digest([]byte(src)) != a.Grade.AnswerHash || digest([]byte(read(prefix+".guest"))) != a.Grade.Exchange {
		panic("changed original evidence")
	}
	return src, true
}

// Source prompts form part of the treatment. A task whose instructions
// changed needs fresh inference. Never reinterpret its original answer.
func regradeAction(r publicRow, t, h task, seed int, p publicReport) string {
	if r.RequestDigest != digest(payload(t, seed, p.Effort, p.Limit)) {
		return "prompt-changed"
	}
	if r.SourceFormat == "absent" {
		return "absent"
	}
	if r.TaskDigest == t.ID && r.AuditDigest == h.ID {
		return "unchanged"
	}
	return "regrade"
}
func regrade(root, projection string) {
	if filepath.Base(root) != root || strings.HasPrefix(root, ".") {
		panic("expected private run ID")
	}
	var p publicReport
	raw := []byte(read(projection))
	check(json.Unmarshal(raw, &p))
	parent := parsedID(raw)
	plan := schedule(seriesMode(root))
	if !slices.Contains([]string{"hosted-direct-v3", "hosted-direct-v4", "hosted-direct-v5", "hosted-direct-v6", protocol}, p.Protocol) || p.Model != canonical || p.Route != "featherless/bf16" || p.Effort != plan.Effort || p.Limit != plan.Limit || len(p.Blocks) != len(plan.Orders)*len(plan.Orders[0]) {
		panic("unsupported panel")
	}
	if file := stageRoot(root) + "summary"; exists(file) && parsedID([]byte(read(file))) != parent {
		panic("different archived projection")
	}
	sources := map[[2]int]string{}
	keep := map[string]bool{}
	auditPath := stageRoot(root) + "audit"
	haveAudit := exists(auditPath)
	for i, b := range p.Blocks {
		n := len(plan.Orders[0])
		if p.Protocol != "hosted-direct-v3" && (b.Status != "completed" || b.Drain <= 0 || b.Drain < b.Seconds) {
			panic("missing drain receipt")
		}
		if !b.Complete || b.Planned != len(plan.Names) || len(b.Attempts) != b.Planned || b.Seed != plan.First+i/n || b.Width != plan.Orders[i/n][i%n] {
			panic("incomplete or unexpected block")
		}
		for j, r := range b.Attempts {
			if r.Task != plan.Names[j] || !slices.Contains(allTasks, r.Task) || !knownStatus(r.Outcome) || !knownStatus(r.Audit) {
				panic("missing verified grade")
			}
			if r.Lane < 0 || r.Lane >= b.Width {
				panic("bad lane")
			}
			t := load(r.Task)
			if (p.Protocol == protocol || p.Protocol == "hosted-direct-v6" || p.Protocol == "hosted-direct-v5") && r.AllowanceSeconds != int(plan.RequestTime/time.Second) {
				panic("changed allowance")
			}
			if regradeAction(r, t, holdout(t), b.Seed, p) == "prompt-changed" {
				base := fmt.Sprintf("%s%d-c%d-%s", stageRoot(root), b.Seed, b.Width, r.Task)
				var a attempt
				readRecord(base+".json", &a)
				if a.Request != r.RequestDigest || a.Request != digest([]byte(read(base+".request"))) || a.ID != r.TaskDigest || a.Grade.Status != r.Outcome || a.Version != p.Protocol {
					panic("different archived request")
				}
				continue
			}
			if src, ok := originalSource(root, p, b, r, t); ok {
				sources[[2]int{i, j}] = src
				if haveAudit && regradeAction(r, t, holdout(t), b.Seed, p) == "unchanged" {
					keep[r.Task] = true
				}
			}
		}
	}
	var inherited map[string]holdEvidence
	if len(keep) > 0 {
		inherited = auditSubset(auditPath, keep)
	}
	dst := "../.local/v2/" + time.Now().UTC().Format("20060102T150405.000000Z") + "-regrade"
	check(os.Mkdir(dst, 0700))
	fmt.Fprintln(os.Stderr, filepath.Base(dst))
	atomicRecord(dst+"/source", []string{root, parent, workerID(), installedID()})
	var results []recheck

	for i, b := range p.Blocks {
		for j, r := range b.Attempts {
			t := load(r.Task)
			h := holdout(t)
			name := fmt.Sprintf("%s/%d-c%d-%s", dst, b.Seed, b.Width, t.Name)
			row := recheck{Seed: b.Seed, Width: b.Width, Task: r.Task, Original: r.Outcome, OriginalAudit: r.Audit, Now: "absent", Audit: "absent", TaskDigest: t.ID, AuditDigest: h.ID}
			row.Action = regradeAction(r, t, h, b.Seed, p)
			if row.Action == "unchanged" && !haveAudit {
				row.Action = "regrade"
			}
			if row.Action == "unchanged" {
				base := fmt.Sprintf("%d-c%d-%s", b.Seed, b.Width, t.Name)
				var a attempt
				readRecord(stageRoot(root)+base+".json", &a)
				src := verifyGrade(t, a, stageRoot(root)+base)
				proof, ok := inherited[root+"/"+base+".json"]
				if !ok || proof.Status != r.Audit || proof.Passed != r.AuditPassed || proof.Total != r.AuditChecks {
					panic("unverified inherited verdict")
				}
				proof.verify(h, src)
				row.Now = r.Outcome
				row.Audit = r.Audit
			} else if row.Action == "regrade" {
				src, ok := sources[[2]int{i, j}]
				if !ok {
					panic("missing verified source")
				}
				g := run(t, src, r.Lane, name)
				atomicRecord(name+".primary", g)
				if g.Status == "infra" {
					panic("ambiguous primary, inspect lane")
				}
				a := run(h, src, r.Lane, name+".hold")
				atomicRecord(name+".audit", a)
				row.Now = g.Status
				row.Audit = a.Status
				row.GradeSeconds = g.Wall
				row.AuditSeconds = a.Wall
				if a.Status == "infra" {
					panic("ambiguous regrade, inspect lane")
				}
			}
			results = append(results, row)
		}
	}
	out := map[string]any{"Protocol": "isolated-regrade-v2", "OriginalProjection": parent, "Worker": installedID(), "Rows": results}
	atomicRecord(dst+"/summary", out)
	fmt.Println(string(encode(out)))
}
