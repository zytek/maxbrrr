package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

// Only constants and source line/column numbers may leave the compiler.
// Diagnostics can contain arbitrary source text and private paths.
var location = regexp.MustCompile(`(?m)^\./main\.go:([1-9][0-9]{0,5}):([1-9][0-9]{0,5}): ([^\r\n]*)`)

func diagnostic(stderr []byte) string {
	var text strings.Builder
	for _, m := range location.FindAllSubmatch(stderr, 3) {
		kind := "compile error"
		for _, s := range []string{"syntax error", "undefined", "not used", "cannot use", "no new variables", "has no field or method", "mismatched types", "invalid operation", "not enough arguments", "too many arguments", "missing return"} {
			if bytes.Contains(m[3], []byte(s)) {
				kind = s
				break
			}
		}
		fmt.Fprintf(&text, " Line %s, column %s (%s).", m[1], m[2], kind)
	}
	return text.String()
}

func repairTask(t task, parent attempt, path string) task {
	if parent.Grade.AnswerHash == "" {
		return t
	}
	source := verifyGrade(t, parent, path)
	// Match the source to the same route's stream before returning it to that route.
	raw, e := os.ReadFile(path + ".stream")
	check(e)
	got, reason := stream(bytes.NewReader(raw), &attempt{}, time.Now())
	if got != source || reason != "" {
		panic("unverified prior answer")
	}
	cause := "A functional check failed."
	switch parent.Grade.Status {
	case "compile":
		var r struct{ Stderr []byte }
		check(json.Unmarshal([]byte(read(path+".guest")), &r))
		cause = "The program did not compile." + diagnostic(r.Stderr)
	case "query":
		cause = "The query was rejected or returned the wrong column shape."
	case "format":
		cause = "The output did not follow the required JSON record format."
	case "sql_budget", "timeout":
		cause = "Execution exceeded the resource budget."
	case "overflow":
		cause = "The output was too large."
	case "runtime":
		cause = "The program exited unsuccessfully."
	}
	t.Prompt += "\n\nRevise your earlier submission. " + cause + " Recheck the full contract and return only the complete replacement in the requested format. Earlier submission follows.\n" + source
	return t
}

func recoveryInput(root string, b publicBlock, r publicRow, guided bool) task {
	t := load(r.Task)
	if !guided {
		return t
	}
	p := fmt.Sprintf("../.local/v2/%s/%d-c%d-%s", root, b.Seed, b.Width, r.Task)
	var a attempt
	check(json.Unmarshal([]byte(read(p+".json")), &a))
	if a.ID != t.ID || a.Request != r.RequestDigest || a.Grade.Status != r.Outcome {
		panic("parent drift")
	}
	return repairTask(t, a, p)
}

func selected(b publicBlock) []publicRow {
	var rows []publicRow
	for _, r := range b.Attempts {
		if !unresolved(r) && r.Outcome != "pass" {
			rows = append(rows, r)
		}
	}
	return rows
}

func recoveryRoot(parent string) publicReport {
	if filepath.Base(parent) != parent || !strings.HasSuffix(parent, "-challenge-low") {
		panic("requires a challenge-low run ID")
	}
	p := report(parent, "")
	for _, b := range p.Blocks {
		if !b.Complete {
			panic("incomplete parent")
		}
	}
	return p
}
func recoverPanel(parent string) {
	p := recoveryRoot(parent)
	admit()
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Minute)
	defer cancel()
	id := time.Now().UTC().Format("20060102T150405.000000Z")
	for _, arm := range []string{"fresh", "guided"} {
		root := "../.local/v2/" + id + "-" + arm
		check(os.Mkdir(root, 0700))
		check(os.WriteFile(root+"/parent", []byte(parent), 0600))
		fmt.Fprintln(os.Stderr, filepath.Base(root))
	}
	for i, b := range p.Blocks {
		for j := range 2 {
			guided := (i+j)%2 == 1
			arm := "fresh"
			if guided {
				arm = "guided"
			}
			var tasks []task
			for _, r := range selected(b) {
				tasks = append(tasks, recoveryInput(parent, b, r, guided))
			}
			if len(tasks) > 0 {
				runBlock(ctx, "../.local/v2/"+id+"-"+arm, tasks, b.Seed+1000, b.Width, "high")
			}
		}
	}
}

func recoveryReport(root, audit string) publicReport {
	parent := read("../.local/v2/" + root + "/parent")
	p := recoveryRoot(parent)
	guided := strings.HasSuffix(root, "-guided")
	p.Effort = "high"
	p.Protocol = "direct-recovery-v1-fresh"
	if guided {
		p.Protocol = "direct-recovery-v1-guided"
	}
	audits := audited(audit)
	for i, b := range p.Blocks {
		eligible := selected(b)
		v := publicBlock{Width: b.Width, Seed: b.Seed + 1000, Planned: len(eligible)}
		for _, r := range eligible {
			t := recoveryInput(parent, b, r, guided)
			name := fmt.Sprintf("%d-c%d-%s.json", v.Seed, v.Width, r.Task)
			data, e := os.ReadFile("../.local/v2/" + root + "/" + name)
			if os.IsNotExist(e) {
				continue
			}
			check(e)
			var a attempt
			check(json.Unmarshal(data, &a))
			if a.Name != r.Task || a.Width != v.Width || a.Seed != v.Seed || a.Effort != "high" {
				panic("bad repair cell")
			}
			x := row(t, a, root, name, audits)
			v.Attempts = append(v.Attempts, x)
			v.Seconds = max(v.Seconds, x.Validated)
			if x.Outcome == "pass" {
				v.Delivered++
			}
			if unresolved(x) {
				v.Unresolved++
			}
		}
		v.Complete = len(v.Attempts) == v.Planned
		v.MeasuredPeak, v.AtWidth = occupancy(v.Attempts, v.Width)
		p.Blocks[i] = v
	}
	return p
}
