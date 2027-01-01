package main

import (
	"encoding/json"
	"fmt"
	"math"
	"slices"
	"strings"
)

// Compare only complete paired panels. The unit is a task at a requested
// seed. A retry or an extra test case never creates an independent pair.
type cell struct {
	Seed int
	Task string
}
type sample map[cell]publicRow
type comparison struct {
	Both, OnlyFirst, OnlySecond, Neither, Unresolved int
}
type stats struct {
	Width, Attempts, Delivered, Bare, Audited, MissingAudit, Unresolved int
	Wall, LastValidation, AtWidth, DeliveredPerHour                     float64
	MedValidated, P95Validated, MedGrade, P95Grade                      *float64
	Billed, Tokens                                                      int
	ReportedCost                                                        float64
	Outcomes                                                            map[string]int
	VsSerial                                                            *comparison
	VsOriginal                                                          *comparison
	BareAudited                                                         int
	BareAuditedPerHour, AuditedPerHour                                  float64
	AuditedVsSerial, AuditedVsOriginal                                  *comparison
}
type series struct {
	Protocol, Effort, Model, Route string
	Limit                          int
	Results                        []stats
}

func unresolved(r publicRow) bool {
	return slices.Contains(strings.Fields("infra request_timeout cancelled stage_deadline transport identity incomplete protocol provider_error http capacity absent"), r.Outcome)
}

// An absent or pending holdout gets no audited credit. A supplied
// verdict must identify the same fixture set throughout a comparison.
func checkHoldouts(reports ...publicReport) {
	ids := map[string]string{}
	for _, p := range reports {
		for _, b := range p.Blocks {
			for _, r := range b.Attempts {
				if r.Audit == "" || r.Audit == "pending" {
					continue
				}
				if r.AuditDigest == "" || (ids[r.Task] != "" && ids[r.Task] != r.AuditDigest) {
					panic("missing or inconsistent holdout digest")
				}
				ids[r.Task] = r.AuditDigest
			}
		}
	}
}
func auditedSample(rows sample) sample {
	out := sample{}
	for k, r := range rows {
		r.Outcome = auditedOutcome(r)
		out[k] = r
	}
	return out
}
func compareCells(x, y sample) comparison {
	if len(x) != len(y) {
		panic("unpaired panel")
	}
	var d comparison
	for key, a := range x {
		b, ok := y[key]
		if !ok || a.TaskDigest != b.TaskDigest || a.RequestDigest != b.RequestDigest || a.AuditDigest != "" && b.AuditDigest != "" && a.AuditDigest != b.AuditDigest {
			panic("different task or request")
		}
		switch {
		case unresolved(a) || unresolved(b):
			d.Unresolved++
		case a.Outcome == "pass" && b.Outcome == "pass":
			d.Both++
		case a.Outcome == "pass":
			d.OnlyFirst++
		case b.Outcome == "pass":
			d.OnlySecond++
		default:
			d.Neither++
		}
	}
	return d
}
func quantiles(xs []float64) (*float64, *float64) {
	if len(xs) == 0 {
		return nil, nil
	}
	mid := median(xs)
	hi := xs[int(math.Ceil(.95*float64(len(xs))))-1]
	return &mid, &hi
}
func aggregate(in publicReport, base map[int]sample) (series, map[int]sample) {
	checkHoldouts(in)
	s := series{Protocol: in.Protocol, Effort: in.Effort, Model: in.Model, Route: in.Route, Limit: in.Limit}
	cells := map[int]sample{}
	for _, w := range []int{1, 2, 4} {
		sub := sample{}
		cells[w] = sub
		st := stats{Width: w, Outcomes: map[string]int{}}
		var validated, grading []float64
		for _, b := range in.Blocks {
			if b.Width != w {
				continue
			}
			if !b.Complete || len(b.Attempts) != b.Planned || b.Seconds <= 0 || b.MeasuredPeak != w || b.AtWidth <= 0 {
				panic("missing coverage or occupancy")
			}
			st.LastValidation += b.Seconds
			if in.Protocol == protocol || in.Protocol == "hosted-direct-v6" || in.Protocol == "hosted-direct-v5" || in.Protocol == "hosted-direct-v4" {
				if b.Status != "completed" || b.Drain < b.Seconds {
					panic("unverified terminal state")
				}
				st.Wall += b.Drain
			} else {
				st.Wall += b.Seconds
			}
			st.AtWidth += b.AtWidth
			for _, r := range b.Attempts {
				k := cell{b.Seed, r.Task}
				if _, ok := sub[k]; ok || !knownStatus(r.Outcome) || in.Protocol == protocol && r.AllowanceSeconds != 270 {
					panic("duplicate trial or unknown outcome")
				}
				sub[k] = r
				st.Attempts++
				st.Outcomes[r.Outcome]++
				if r.Outcome == "pass" {
					st.Delivered++
					if r.SourceFormat == "bare" {
						st.Bare++
					}
					if r.Audit == "pass" {
						st.Audited++
						if r.SourceFormat == "bare" {
							st.BareAudited++
						}
					}
				}
				if r.Audit == "pending" || r.Audit == "absent" {
					st.MissingAudit++
				}
				if unresolved(r) {
					st.Unresolved++
				}
				if r.Usage != nil {
					st.Tokens += r.Usage.Out
					if r.Usage.Cost != nil {
						st.ReportedCost += *r.Usage.Cost
						st.Billed++
					}
				}
				validated = append(validated, r.Validated-r.Dispatch)
				if r.Grading > 0 {
					grading = append(grading, r.Grading)
				}
			}
		}
		if len(sub) == 0 {
			panic("missing width")
		}
		st.DeliveredPerHour = 3600 * float64(st.Delivered) / st.Wall
		st.BareAuditedPerHour = 3600 * float64(st.BareAudited) / st.Wall
		st.AuditedPerHour = 3600 * float64(st.Audited) / st.Wall
		st.MedValidated, st.P95Validated = quantiles(validated)
		st.MedGrade, st.P95Grade = quantiles(grading)
		if w != 1 {
			d := compareCells(cells[1], sub)
			st.VsSerial = &d
			a := compareCells(auditedSample(cells[1]), auditedSample(sub))
			st.AuditedVsSerial = &a
		}
		if base != nil {
			d := compareCells(base[w], sub)
			st.VsOriginal = &d
			a := compareCells(auditedSample(base[w]), auditedSample(sub))
			st.AuditedVsOriginal = &a
		}
		s.Results = append(s.Results, st)
	}
	return s, cells
}
func summarize(files []string) {
	var base map[int]sample
	var first publicReport
	for i, p := range files {
		var in publicReport
		check(json.Unmarshal([]byte(read(p)), &in))
		if i == 0 {
			first = in
		} else if first.Protocol != in.Protocol || first.Model != in.Model || first.Route != in.Route || first.Limit != in.Limit || first.Effort != in.Effort {
			panic("incompatible repeat")
		}
		checkHoldouts(first, in)
		s, cells := aggregate(in, base)
		if i == 0 {
			base = cells
		}
		fmt.Println(string(encode(s)))
	}
}
