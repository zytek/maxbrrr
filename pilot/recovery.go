package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const revisionPrompt = "Review your previous submission against the original requirements. Check correctness, edge cases, and output format. Return only the complete replacement in the originally requested format."

func repairTask(t task, parent attempt, path string) task {
	if parent.Grade.AnswerHash == "" {
		panic("cannot revise missing source")
	}
	source := verifyGrade(t, parent, path)
	// Match the source to the same route's stream before returning it to that route.
	raw, e := os.ReadFile(path + ".stream")
	check(e)
	got, reason := stream(bytes.NewReader(raw), &attempt{}, time.Now())
	if got != source || reason != "" {
		panic("unverified prior answer")
	}
	t.Prior = source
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
		if !unresolved(r) && r.Outcome != "pass" && r.SourceFormat != "absent" {
			rows = append(rows, r)
		}
	}
	return rows
}

func recoveryRoot(parent string) publicReport {
	if filepath.Base(parent) != parent || !isPanel(seriesMode(parent)) {
		panic("requires a standard or challenge run ID")
	}
	p := report(parent, "")
	for _, b := range p.Blocks {
		if !b.Complete {
			panic("incomplete parent")
		}
	}
	return p
}
func recoverPanel(parentCtx context.Context, parent string, control bool) string {
	p := recoveryRoot(parent)
	if control && p.Effort != "low" {
		panic("fresh study requires low effort")
	}
	plan := schedule(seriesMode(parent))
	parentCtx = admit(parentCtx)
	if !fullOpportunity(parentCtx, time.Now(), plan.RequestTime) {
		panic("insufficient revision budget")
	}
	atomicRecord("../.local/v2/"+parent+"/revision.claim", map[string]any{"fresh": control})
	ctx, cancel := context.WithTimeout(parentCtx, 90*time.Minute)
	defer cancel()
	id := time.Now().UTC().Format("20060102T150405.000000Z")
	arms := []string{"static"}
	if control {
		arms = append(arms, "fresh")
	}
	for _, arm := range arms {
		root := "../.local/v2/" + id + "-" + arm
		check(os.Mkdir(root, 0700))
		check(os.WriteFile(root+"/parent", []byte(parent), 0600))
		if arm == "static" {
			trackStage(ctx, root, "Static")
		}
		fmt.Fprintln(os.Stderr, filepath.Base(root))
	}
	for i, b := range p.Blocks {
		for j := range arms {
			guided := arms[(i+j)%len(arms)] == "static"
			arm := "fresh"
			if guided {
				arm = "static"
			}
			var tasks []task
			for _, r := range selected(b) {
				tasks = append(tasks, recoveryInput(parent, b, r, guided))
			}
			runBlock(ctx, "../.local/v2/"+id+"-"+arm, tasks, b.Seed+1000, b.Width, plan)
		}
	}
	return id + "-static"
}

func recoveryReport(root, audit string) publicReport {
	parent := read("../.local/v2/" + root + "/parent")
	p := recoveryRoot(parent)
	guided := strings.HasSuffix(root, "-static")

	p.Protocol = revisionVersion + "fresh"
	if guided {
		p.Protocol = revisionVersion + "static"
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
			if a.AllowanceSeconds != int(schedule(seriesMode(parent)).RequestTime/time.Second) || a.Limit != p.Limit || a.Name != r.Task || a.Width != v.Width || a.Seed != v.Seed || a.Effort != p.Effort {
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
		finishBlock("../.local/v2/"+root, &v)
		p.Blocks[i] = v
	}
	return p
}
