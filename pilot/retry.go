package main

import (
	"context"
	"fmt"
	"os"
	"strings"
	"time"
)

// A 429 has no model answer. Reissue it in a separate sparse block. Keep
// its original cell key but never merge this block into a timed comparison.
const retryVersion = "hosted-429-v1"
const maxWaves = 5

type retryWave struct {
	Stage string
	Round int
	Block publicBlock
}
type retryProjection struct {
	Answers                                 retryCounts
	Version, Original, Model, Route, Effort string
	Waves                                   []retryWave
}
type retryGroup struct {
	stage       string
	seed, width int
	tasks       []task
}

func rejected(r publicRow) bool {
	return r.HTTP == 429 && r.Outcome == "http" && r.SourceFormat == "absent" && r.Usage == nil
}

// Incomplete streams can be billable. Only an explicit second mode may
// replace one with no visible delta or usage. Never retry a timeout.
func retryable(r publicRow, interrupted bool) bool {
	return rejected(r) || (interrupted && r.HTTP == 200 && r.Outcome == "incomplete" && r.SourceFormat == "absent" && r.Visible == nil && r.Usage == nil && r.StreamError == 0)
}

func retryInputs(p campaignProjection, direct string, interrupted bool) []retryGroup {
	var groups []retryGroup
	for _, stage := range []string{"screen", "direct", "static"} {
		s := p.Direct
		if stage == "screen" {
			s = p.Screen
		}
		if stage == "static" {
			s = p.Static
		}
		for i, b := range s.Blocks {
			g := retryGroup{stage: stage, seed: b.Seed, width: b.Width}
			for _, r := range b.Attempts {
				if !retryable(r, interrupted) {
					continue
				}
				t := load(r.Task)
				if stage == "static" {
					parent := p.Direct.Blocks[i]
					for _, a := range selected(parent) {
						if a.Task == r.Task {
							t = recoveryInput(direct, parent, a, true)
						}
					}
					if t.Prior == "" {
						panic("missing original for rejected revision")
					}
				}
				if t.ID != r.TaskDigest || digest(payload(t, b.Seed, s.Effort, s.Limit)) != r.RequestDigest {
					panic("retry request drift")
				}
				g.tasks = append(g.tasks, t)
			}
			if len(g.tasks) > 0 {
				groups = append(groups, g)
			}
		}
	}
	return groups
}

func retryAudit(ctx context.Context, id string) {
	f, e := os.OpenFile(stageRoot(id)+"audit", os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	check(e)
	ok := audit(ctx, f, []string{id})
	check(f.Sync())
	check(f.Close())
	if !ok {
		panic("incomplete retry audit")
	}
}

func retryBlock(id string, g retryGroup, plan design) publicBlock {
	root := stageRoot(id)
	audits := audited(root + "audit")
	b := publicBlock{Seed: g.seed, Width: g.width, Planned: len(g.tasks)}
	for _, t := range g.tasks {
		name := fmt.Sprintf("%d-c%d-%s.json", g.seed, g.width, t.Name)
		var a attempt
		readRecord(root+name, &a)
		if a.Name != t.Name || a.Width != g.width || a.Seed != g.seed || a.Effort != plan.Effort || a.Limit != plan.Limit || a.AllowanceSeconds != int(plan.RequestTime/time.Second) {
			panic("retry cell mismatch")
		}
		r := row(t, a, id, name, audits)
		if r.Audit == "pending" {
			panic("missing retry audit")
		}
		b.Attempts = append(b.Attempts, r)
		b.Seconds = max(b.Seconds, r.Validated)
		if r.Outcome == "pass" {
			b.Delivered++
		}
		if unresolved(r) {
			b.Unresolved++
		}
	}
	finishBlock(root, &b)
	if !b.Complete {
		panic("missing retry receipt")
	}
	return b
}

func retryCampaign(ctx context.Context, parent, id string, live bool) retryProjection {
	interrupted := strings.HasSuffix(id, "-retrymissing")
	if !strings.HasSuffix(parent, "-campaign") || (!strings.HasSuffix(id, "-retry429") && !interrupted) {
		panic("expected campaign and retry IDs")
	}
	root := stageRoot(id)
	orig := stageRoot(parent)
	var direct string
	readRecord(orig+"Direct", &direct)
	var in intent
	readRecord(orig+"intent", &in)
	if in.Profile != profileName(in.Mode) || in.Mode != seriesMode(direct) || in.Worker != installedID() || in.Schedule != digest(encode(schedule(in.Mode))) {
		panic("different deployment or schedule")
	}
	var owner string
	readRecord(stageRoot(direct)+"owner", &owner)
	if owner != parent {
		panic("campaign owner mismatch")
	}
	p := campaignReport(direct)
	groups := retryInputs(p, direct, interrupted)
	if len(groups) == 0 {
		panic("no eligible interruptions")
	}
	out := retryProjection{Version: retryVersion, Original: parsedID(encode(p)), Model: p.Direct.Model, Route: p.Direct.Route, Effort: p.Direct.Effort}
	if interrupted {
		out.Version = "hosted-missing-v1"
	}
	if live {
		ctx = admit(ctx)
		check(os.Mkdir(root, 0700))
		atomicRecord(root+"parent", parent)
		atomicRecord(root+"build", buildID())
		atomicRecord(orig+"retry429.claim", id)
		fmt.Fprintln(os.Stderr, id)
	} else {
		var claimed string
		readRecord(orig+"retry429.claim", &claimed)
		if claimed != id {
			panic("wrong retry claim")
		}
	}
	// New misses from reissued direct requests get exactly one ordinary
	// revision opportunity. Neither screen nor revision misses get another.
	for i := 0; i < len(groups); i++ {
		g := groups[i]
		plan := schedule(in.Mode)
		if g.stage == "screen" {
			plan = schedule("screen")
			if p.Screen.Effort == "low" {
				plan = schedule("screen-low")
			}
		}
		var revisions []task
		for round := 1; round <= maxWaves && len(g.tasks) > 0; round++ {
			waveID := fmt.Sprintf("%s-%d-%d", id, i, round)
			dir := stageRoot(waveID)
			if live {
				if round > 1 {
					select {
					case <-ctx.Done():
						panic("retry deadline")
					case <-time.After(time.Second * time.Duration(5<<(round-2))):
					}
				}
				check(os.Mkdir(dir, 0700))
				runBlock(ctx, strings.TrimSuffix(dir, "/"), g.tasks, g.seed, g.width, plan)
				retryAudit(ctx, waveID)
			}
			b := retryBlock(waveID, g, plan)
			out.Waves = append(out.Waves, retryWave{g.stage, round, b})
			var pending []task
			for j, r := range b.Attempts {
				if rejected(r) {
					pending = append(pending, g.tasks[j])
				}
			}
			if g.stage == "direct" {
				for _, r := range selected(b) {
					revisions = append(revisions, recoveryInput(waveID, b, r, true))
				}
			}
			g.tasks = pending
		}
		if len(revisions) > 0 {
			groups = append(groups, retryGroup{"new-static", g.seed + 1000, g.width, revisions})
		}
	}
	out.Answers = retryScores(p, out.Waves, interrupted)
	if live {
		atomicRecord(root+"projection", out)
	} else if parsedID([]byte(read(root+"projection"))) != parsedID(encode(out)) {
		panic("retry projection drift")
	}
	return out
}

// Counts describe answer quality only. Sparse retries are neither a fresh
// seed nor evidence of performance at the originally requested width.
type retryCounts struct {
	Planned, FirstResolved, FirstAudited, RevisionsResolved, RecoveredAudited, EventualAudited, Unresolved int
}

func retryScores(p campaignProjection, waves []retryWave, interrupted bool) retryCounts {
	type key struct {
		seed, width int
		task        string
	}
	first, rev := map[key]publicRow{}, map[key]publicRow{}
	apply := func(stage string, b publicBlock, original bool) {
		if stage == "screen" {
			return
		}
		for _, r := range b.Attempts {
			if retryable(r, original && interrupted) {
				continue
			}
			k := key{b.Seed, b.Width, r.Task}
			target := first
			if stage == "static" || stage == "new-static" {
				target = rev
				k.seed -= 1000
			}
			if _, ok := target[k]; ok {
				panic("duplicate delivered attempt")
			}
			target[k] = r
		}
	}
	var d retryCounts
	for _, b := range p.Direct.Blocks {
		d.Planned += b.Planned
		apply("direct", b, true)
	}
	for _, b := range p.Static.Blocks {
		apply("static", b, true)
	}
	for _, w := range waves {
		apply(w.Stage, w.Block, false)
	}
	d.Unresolved = d.Planned
	for k, r := range first {
		verdict := auditedOutcome(r)
		if verdict == "infra" {
			continue
		}
		d.FirstResolved++
		if verdict == "pass" {
			d.FirstAudited++
		}
		if len(selected(publicBlock{Attempts: []publicRow{r}})) > 0 {
			v, ok := rev[k]
			if !ok || auditedOutcome(v) == "infra" {
				continue
			}
			d.RevisionsResolved++
			if auditedOutcome(v) == "pass" {
				d.RecoveredAudited++
			}
		}
		d.Unresolved--
	}
	d.EventualAudited = d.FirstAudited + d.RecoveredAudited
	return d
}
