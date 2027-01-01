package main

import (
	"encoding/json"
	"fmt"
	"slices"
)

// Each arm is a separate policy on the same initial panel. Pending audits,
// unattempted repairs and transport failures cannot silently disappear.
type delivery struct {
	BareFirstAudited, BareRecoveredAudited, BareEventualAudited                              int
	BareFirstPerHour, FirstPerHour, BareEventualPerHour, EventualPerHour                     float64
	Width, Seeds, Planned, First, FirstAudited, FirstUnresolved, NoSource                    int
	Eligible, Attempted, Recovered, RecoveredAudited, StillFailed, RepairUnresolved, Missing int
	Eventual, EventualAudited, AuditLoss, AuditUnknown                                       int
	ChargedRows, MissingCost                                                                 int
	IncompleteBlocks                                                                         int
	FirstSeconds, AddedSeconds, MeasuredDrain, ReportedCost                                  float64
}

func (d *delivery) charge(r publicRow) {
	if r.Usage == nil || r.Usage.Cost == nil {
		d.MissingCost++
		return
	}
	d.ChargedRows++
	d.ReportedCost += *r.Usage.Cost
}
func (d *delivery) verified(r publicRow) bool {
	switch r.Audit {
	case "pass":
		return true
	case "", "pending", "absent", "infra":
		d.AuditUnknown++
	default:
		d.AuditLoss++
	}
	return false
}
func joined(p, c publicReport, seeds, width int) delivery {
	if p.Protocol != protocol || !slices.Contains([]string{revisionVersion + "static", revisionVersion + "fresh"}, c.Protocol) ||
		p.Model != c.Model || p.Route != c.Route || p.Effort != c.Effort || p.Limit != c.Limit || len(p.Blocks) != len(c.Blocks) {
		panic("incompatible policy reports")
	}
	checkHoldouts(p, c)
	var directDrain float64
	d := delivery{Width: width, Seeds: seeds}
	seen := map[int]bool{}
	for i, b := range p.Blocks {
		if b.Width != width || b.Seed < 301 || b.Seed >= 301+seeds {
			continue
		}
		r := c.Blocks[i]
		if !b.Complete || len(b.Attempts) != b.Planned || r.Width != width || r.Seed != b.Seed+1000 || seen[b.Seed] || r.Planned != len(selected(b)) {
			panic("mismatched block")
		}
		seen[b.Seed] = true
		d.Planned += b.Planned
		directDrain += b.Drain
		d.FirstSeconds += b.Seconds
		d.AddedSeconds += r.Seconds
		d.MeasuredDrain += b.Drain + r.Drain
		if !r.Complete {
			d.IncompleteBlocks++
		}
		eligible := map[string]string{}
		for _, a := range b.Attempts {
			d.charge(a)
			switch {
			case unresolved(a):
				d.FirstUnresolved++
			case a.Outcome == "pass":
				d.First++
				if d.verified(a) {
					d.FirstAudited++
					if a.SourceFormat == "bare" {
						d.BareFirstAudited++
					}
				}
			case a.SourceFormat == "absent":
				d.NoSource++
			default:
				eligible[a.Task] = a.TaskDigest
				d.Eligible++
			}
		}
		for _, a := range r.Attempts {
			if id, ok := eligible[a.Task]; !ok || id != a.TaskDigest || !knownStatus(a.Outcome) {
				panic("unexpected or repeated revision")
			}
			delete(eligible, a.Task)
			d.Attempted++
			d.charge(a)
			switch {
			case unresolved(a):
				d.RepairUnresolved++
			case a.Outcome == "pass":
				d.Recovered++
				if d.verified(a) {
					d.RecoveredAudited++
					if a.SourceFormat == "bare" {
						d.BareRecoveredAudited++
					}
				}
			default:
				d.StillFailed++
			}
		}
		d.Missing += len(eligible)
	}
	if len(seen) != seeds || d.Planned != d.First+d.FirstUnresolved+d.NoSource+d.Eligible ||
		d.Eligible != d.Missing+d.RepairUnresolved+d.Recovered+d.StillFailed {
		panic("unbalanced counts")
	}
	d.Eventual = d.First + d.Recovered
	d.EventualAudited = d.FirstAudited + d.RecoveredAudited
	d.BareEventualAudited = d.BareFirstAudited + d.BareRecoveredAudited
	if directDrain > 0 {
		d.FirstPerHour = 3600 * float64(d.FirstAudited) / directDrain
		d.BareFirstPerHour = 3600 * float64(d.BareFirstAudited) / directDrain
	}
	if d.MeasuredDrain > 0 && d.IncompleteBlocks == 0 {
		d.EventualPerHour = 3600 * float64(d.EventualAudited) / d.MeasuredDrain
		d.BareEventualPerHour = 3600 * float64(d.BareEventualAudited) / d.MeasuredDrain
	}
	return d
}

// Parent and child are rebuilt from checked private evidence. Public summaries
// carry only an opaque digest of that common parent projection.
func policy(root, parentAudit, childAudit string) {
	c := report(root, childAudit)
	parent := read("../.local/v2/" + root + "/parent")
	p := report(parent, parentAudit)
	var rows []delivery
	for _, n := range []int{3, 5} {
		if len(p.Blocks) < 3*n {
			continue
		}
		for _, w := range []int{1, 2, 4} {
			rows = append(rows, joined(p, c, n, w))
		}
	}
	fmt.Println(string(encode(struct {
		Version, Arm, Effort, Parent, Child string
		Results                             []delivery
	}{"policy-v1", c.Protocol, c.Effort, projectionID(p), projectionID(c), rows})))
}
func projectionID(p publicReport) string {
	// Match parsed JSON independently of incidental whitespace.
	return parsedID(encode(p))
}
func parsedID(data []byte) string {
	var value any
	check(json.Unmarshal(data, &value))
	return digest(encode(value))
}
