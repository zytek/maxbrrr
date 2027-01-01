package main

import (
	"encoding/json"
	"fmt"
	"os"
	"reflect"
	"regexp"
	"slices"
	"strings"
	"time"
)

type sideResult struct {
	OverBudget, ReportedOutputTokens                                                     int
	OutputTokensPerSecond                                                                *float64
	Planned, Admitted, Terminal, Missing, Unresolved, Audited, BareAudited, MissingUsage int
	Drain, FullWidth, GradeWait                                                          float64
	P95                                                                                  *float64
	Rows                                                                                 []pairCell
}
type blockResult struct {
	Reason string
	blockPlan
	Sides                              [2]sideResult
	Complete, TimingComparable         bool
	JointFullWidth, LaunchSpread, Wall float64
	Matched                            *comparison `json:",omitempty"`
}
type pairSummary struct {
	FirstComplete, RepeatComplete, RecoveryComplete, FirstTiming, RecoveryTiming, TimingEligible bool
	Holdouts                                                                                     map[string]string
	Gate                                                                                         *dualGate `json:",omitempty"`
	Totals                                                                                       [2]sideSummary

	Version, Profile, Build, Schedule, Worker string
	Deployments                               [2]string
	Effort                                    string
	Tasks                                     map[string]taskIdentity
	Blocks                                    []blockResult
	Complete                                  bool
	Seconds                                   float64
}

func exists(p string) bool {
	_, e := os.Stat(p)
	if os.IsNotExist(e) {
		return false
	}
	check(e)
	return true
}
func readRecord(name string, v any) { check(json.Unmarshal([]byte(read(name)), v)) }
func verifiedPairCell(base string, t task, p dualPlan, b blockPlan, side int) pairCell {
	var r pairCell
	readRecord(base+".done", &r)
	d := p.Config.Sides[side]
	wire := localPayload(d, t, b.Seed, p.Design)
	if r.OverBudget != exceeds(r.Usage, p.Design.Limit) || read(base+".request") != string(wire) || digest(wire) != r.Wire || r.TaskID != t.ID || r.Task != t.Name || r.Workload != digest(payload(t, b.Seed, p.Design.Effort, p.Design.Limit)) || r.Dispatch < 0 || r.Service < 0 || r.Grading < 0 || r.Wait < 0 || r.End+1e-6 < r.Dispatch+r.Service+r.Wait+r.Grading || !knownStatus(r.Outcome) || !knownStatus(r.Audit) {
		panic("invalid paired evidence")
	}
	if r.Format == "absent" {
		if r.Lane != -1 || r.Outcome == "absent" || r.Outcome == "infra" || exists(base+".answer") || r.Audit != "absent" || r.Outcome != "length" && !unresolved(publicRow{Outcome: r.Outcome}) {
			panic("missing source")
		}
		if r.Outcome == "length" {
			var a attempt
			_, reason := streamFor(strings.NewReader(read(base+".stream")), &a, time.Now(), d.Model)
			if reason != "length" || r.HTTP != 200 || !reflect.DeepEqual(r.Usage, a.Usage) {
				panic("invalid length evidence")
			}
		}
		return r
	}
	if r.Lane/4 != side^b.Swap || r.Lane < 0 || r.Lane > 7 || r.HTTP != 200 {
		panic("wrong grade lane or HTTP status")
	}
	src := read(base + ".answer")
	var a attempt
	text, why := streamFor(strings.NewReader(read(base+".stream")), &a, time.Now(), d.Model)
	if text != src || why != "" || !reflect.DeepEqual(a.Usage, r.Usage) || !slices.Contains([]string{"fenced", "bare"}, r.Format) || (r.Format == "bare") != (clean(src) == strings.TrimSpace(src)) {
		panic("stream mismatch")
	}
	var g grade
	readRecord(base+".grade", &g)
	verifySourceGrade(t, attempt{Lane: r.Lane, Grade: g}, base, src)
	if g.Status != r.Outcome {
		panic("primary mismatch")
	}
	if g.Status != "infra" {
		h := holdout(t)
		readRecord(base+".audit", &g)
		verifySourceGrade(h, attempt{Lane: r.Lane, Grade: g}, base+".hold", src)
		if g.Status != r.Audit || r.AuditID != h.ID {
			panic("holdout mismatch")
		}
	} else if r.Audit != "absent" {
		panic("unexpected audit")
	}
	return r
}

func pairReport(id string) pairSummary { return readPair(stageRoot(id)) }
func readPair(root string) pairSummary {
	var p dualPlan
	readRecord(root+"plan", &p)
	p.Config.validate()
	expected := planPair(p.Profile, p.Config)
	validID := regexp.MustCompile("^[a-f0-9]{64}$")
	if !reflect.DeepEqual(expected.Holdouts, p.Holdouts) || !validID.MatchString(p.Build) || !validID.MatchString(p.Worker) || p.Version != dualVersion || !reflect.DeepEqual(expected.Design, p.Design) || !reflect.DeepEqual(expected.Blocks, p.Blocks) || !reflect.DeepEqual(expected.Tasks, p.Tasks) || p.Schedule != expected.Schedule {
		panic("incompatible paired plan")
	}
	s := pairSummary{Holdouts: p.Holdouts, Version: p.Version, Profile: p.Profile, Build: p.Build, Schedule: p.Schedule, Worker: p.Worker, Tasks: p.Tasks, Effort: p.Config.Effort}
	for i, e := range p.Config.Sides {
		s.Deployments[i] = digest(encode(e))
	}
	complete := true
	for i, b := range p.Blocks {
		r := blockResult{blockPlan: b}
		var receipt pairDrain
		file := fmt.Sprintf("%s%03d.drain", root, i)
		if exists(file) {
			readRecord(file, &receipt)
			if receipt != sealBlock(root, p, i, receipt.Reason, receipt.Seconds) || !complete {
				panic("changed or out-of-order receipt")
			}
		}
		r.Complete = receipt.Complete
		r.Reason = receipt.Reason
		if !slices.Contains([]string{"", "completed", "cancelled", "deadline", "grader", "capacity", "identity", "http", "provider_error"}, r.Reason) {
			panic("invalid reason")
		}
		samples := [2]sample{{}, {}}
		var all []publicRow
		first, last := 1e10, 0.
		for side := range 2 {
			if b.Mask&(1<<side) == 0 {
				continue
			}
			v := &r.Sides[side]
			if b.Kind == "static" && !complete && !exists(file) {
				// No eligibility claim for a parent which may have stopped mid-block.
				if !parentsDone(root, p, i) {
					v.Planned = -1
					continue
				}
			}
			tasks := pairTasks(p, root, i, side)
			v.Planned = len(tasks)
			v.Drain = receipt.Seconds[side]
			var spans []publicRow
			var lat []float64
			var tokens int
			start, end := 1e10, 0.
			for _, t := range tasks {
				base := cellPath(root, i, side, t.Name)
				if exists(base + ".request") {
					if read(base+".request") != string(localPayload(p.Config.Sides[side], t, b.Seed, p.Design)) {
						panic("unverified admission")
					}
					v.Admitted++
				}
				if !exists(base + ".done") {
					continue
				}
				x := verifiedPairCell(base, t, p, b, side)
				if r.Complete && (x.End > v.Drain || x.Outcome == "capacity" || x.Outcome == "stage_deadline" || x.Outcome == "identity" || x.Outcome == "infra" || x.Audit == "infra" || fatalCode(x.HTTP)) {
					panic("inconsistent drain")
				}
				v.Rows = append(v.Rows, x)
				v.Terminal++
				v.GradeWait += x.Wait
				if x.OverBudget {
					v.OverBudget++
				}
				if x.Usage == nil {
					v.MissingUsage++
				} else {
					tokens += x.Usage.Out
				}
				start = min(start, x.Dispatch)
				end = max(end, x.Dispatch+x.Service)
				if x.Dispatch > 0 {
					spans = append(spans, publicRow{Dispatch: x.Dispatch, Service: x.Service})
					lat = append(lat, x.End-x.Dispatch)
				}
				o := auditedOutcome(publicRow{Outcome: x.Outcome, Audit: x.Audit})
				if o == "pass" {
					v.Audited++
					if x.Format == "bare" {
						v.BareAudited++
					}
				}
				if o == "infra" {
					v.Unresolved++
				}
				samples[side][cell{b.Seed, t.Name}] = publicRow{Outcome: o, TaskDigest: x.TaskID, RequestDigest: x.Workload}
			}
			v.Missing = v.Planned - v.Terminal
			if r.Complete && (v.Missing != 0 || v.Admitted != v.Planned) {
				panic("missing terminal record")
			}
			v.ReportedOutputTokens = tokens
			if r.Complete && v.OverBudget == 0 && v.Unresolved == 0 && v.MissingUsage == 0 && end > start && tokens > 0 {
				rate := float64(tokens) / (end - start)
				v.OutputTokensPerSecond = &rate
			}
			_, v.P95 = quantiles(lat)
			peak, at := occupancy(spans, b.Width)
			if peak > b.Width {
				panic("invalid occupancy")
			}
			v.FullWidth = at
			slices.SortFunc(spans, func(a, b publicRow) int {
				if a.Dispatch < b.Dispatch {
					return -1
				}
				if a.Dispatch > b.Dispatch {
					return 1
				}
				return 0
			})
			for _, x := range spans[:min(len(spans), b.Width)] {
				first = min(first, x.Dispatch)
				last = max(last, x.Dispatch)
			}
			all = append(all, spans...)
		}
		r.Wall = max(r.Sides[0].Drain, r.Sides[1].Drain)
		r.LaunchSpread = max(0, last-first)
		_, r.JointFullWidth = occupancy(all, 2*b.Width)
		if r.Complete && b.Mask == 3 && b.Kind != "static" {
			x := compareCells(samples[0], samples[1])
			r.Matched = &x
			r.TimingComparable = r.JointFullWidth > 0 && r.LaunchSpread <= .1 && x.Unresolved == 0 && r.Sides[0].OverBudget+r.Sides[1].OverBudget == 0
		}
		complete = complete && r.Complete
		s.Blocks = append(s.Blocks, r)
	}
	if exists(root + "elapsed") {
		var end pairEnd
		readRecord(root+"elapsed", &end)
		if end != finishPair(root, p, end.Seconds) {
			panic("changed campaign clock")
		}
		s.Seconds = end.Seconds
		for _, b := range s.Blocks {
			end.Seconds -= b.Wall
		}
		if end.Seconds < -1e-6 {
			panic("campaign shorter than its blocks")
		}
		s.Complete = complete && s.Seconds > 0
	}
	s.Gate = diagnose(s)
	assessTiming(&s)
	for k := range 2 {
		s.Totals[k] = summarizeSide(s, k)
	}
	return s
}
func parentsDone(root string, p dualPlan, i int) bool {
	for j, b := range p.Blocks[:i] {
		if b.Kind == "first" {
			f := fmt.Sprintf("%s%03d.drain", root, j)
			if !exists(f) {
				return false
			}
			var r pairDrain
			readRecord(f, &r)
			if !r.Complete {
				return false
			}
		}
	}
	return true
}

// A synthetic run is never a hardware control. Joining a live check is
// deliberate and matches both deployments in order, down to launch IDs.
type checkedPair struct {
	HardwareTimingEligible bool
	Run, Check             pairSummary
}

func bindCheck(s, c pairSummary) checkedPair {
	if s.Profile != "standard" && s.Profile != "standard5" || c.Profile != "check" || s.Version != c.Version || s.Build != c.Build || s.Worker != c.Worker || s.Deployments != c.Deployments || s.Effort != c.Effort || !reflect.DeepEqual(s.Tasks, c.Tasks) || !reflect.DeepEqual(s.Holdouts, c.Holdouts) {
		panic("unmatched deployment control")
	}
	return checkedPair{s.TimingEligible && c.TimingEligible && c.Gate != nil && c.Gate.Eligible && c.Gate.WorkMatched, s, c}
}
