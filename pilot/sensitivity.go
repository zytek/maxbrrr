package main

import (
	"encoding/json"
	"fmt"
)

// A task and requested seed define one comparison. Both stages use the
// original cell identity, even when comparing two different revisions.
type sensitivity struct {
	Seeds, Width     int
	Policy           string
	Serial, Parallel widthResult
	Paired           comparison
	OmitSeed         []omission
	OmitTask         []omission
}
type widthResult struct {
	Planned, Audited, BareAudited, Unknown int
	BarePerHour                            float64
	Seconds, PerHour, AtWidth              float64
}
type omission struct {
	Seed         int    `json:",omitempty"`
	Task         string `json:",omitempty"`
	Net, Unknown int
}

func auditedOutcome(r publicRow) string {
	if unresolved(r) {
		return "infra"
	}
	if r.Outcome != "pass" {
		return r.Outcome
	}
	if r.Audit == "pass" {
		return "pass"
	}
	if !knownStatus(r.Audit) || unresolved(publicRow{Outcome: r.Audit}) {
		return "infra"
	}
	return "wrong"
}
func policyCells(p, c publicReport, width, seeds int, revise bool) (sample, widthResult) {
	rows := sample{}
	var result widthResult
	for i, b := range p.Blocks[:3*seeds] {
		if b.Width != width {
			continue
		}
		if b.MeasuredPeak != width || b.AtWidth <= 0 || b.AtWidth > b.Drain {
			panic("unverified occupancy")
		}
		result.Seconds += b.Drain
		result.AtWidth += b.AtWidth
		revisions := map[string]publicRow{}
		if revise {
			result.Seconds += c.Blocks[i].Drain
			for _, r := range c.Blocks[i].Attempts {
				revisions[r.Task] = r
			}
		}
		for _, r := range b.Attempts {
			picked := r
			if x, ok := revisions[r.Task]; ok {
				picked = x
			}
			r.Outcome = auditedOutcome(picked)
			rows[cell{b.Seed, r.Task}] = r
			result.Planned++
			if r.Outcome == "pass" {
				result.Audited++
				if picked.SourceFormat == "bare" {
					result.BareAudited++
				}
			}
			if unresolved(r) {
				result.Unknown++
			}
		}
	}
	result.BarePerHour = 3600 * float64(result.BareAudited) / result.Seconds
	result.PerHour = 3600 * float64(result.Audited) / result.Seconds
	return rows, result
}
func omit(a, b sample, seed int, name string) omission {
	x, y := sample{}, sample{}
	for k, v := range a {
		if k.Seed != seed && k.Task != name {
			x[k], y[k] = v, b[k]
		}
	}
	d := compareCells(x, y)
	return omission{seed, name, d.OnlySecond - d.OnlyFirst, d.Unresolved}
}
func sensitivities(p, c publicReport) []sensitivity {
	forecastPair(p, c)
	checkHoldouts(p, c)
	if p.Protocol != protocol && p.Protocol != "hosted-direct-v6" && p.Protocol != "hosted-direct-v5" && p.Protocol != "hosted-direct-v4" {
		panic("requires drain receipts")
	}
	var out []sensitivity
	for _, n := range []int{3, 5} {
		if len(p.Blocks) < 3*n {
			break
		}
		for _, policy := range []string{"first", "static"} {
			a, serial := policyCells(p, c, 1, n, policy == "static")
			for _, w := range []int{2, 4} {
				b, wide := policyCells(p, c, w, n, policy == "static")
				s := sensitivity{Seeds: n, Width: w, Policy: policy, Serial: serial, Parallel: wide, Paired: compareCells(a, b)}
				for seed := 301; seed < 301+n; seed++ {
					s.OmitSeed = append(s.OmitSeed, omit(a, b, seed, ""))
				}
				for _, r := range p.Blocks[0].Attempts {
					s.OmitTask = append(s.OmitTask, omit(a, b, 0, r.Task))
				}
				out = append(out, s)
			}
		}
	}
	return out
}
func sensitivityReport(parent, child string) {
	var p, c publicReport
	check(json.Unmarshal([]byte(read(parent)), &p))
	check(json.Unmarshal([]byte(read(child)), &c))
	fmt.Println(string(encode(map[string]any{"Protocol": "paired-sensitivity-v1", "Original": projectionID(p), "Revision": projectionID(c), "Rows": sensitivities(p, c)})))
}
