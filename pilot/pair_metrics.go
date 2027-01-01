package main

// Diagnostics and repeat controls are deliberately separate from first-pass
// quality. Rates charge the endpoint's full block drain, including audits.
type dualGate struct {
	Eligible                       bool
	Solo, Paired, Slowdown         [2]float64
	GradeP95, GradeSkew, DrainSkew float64
}

func diagnose(s pairSummary) *dualGate {
	if !s.Complete || (s.Profile != "simulate" && s.Profile != "check") {
		return nil
	}
	g := dualGate{Eligible: true}
	var solo, paired, grade, drain [2][]float64
	var grades []float64
	for _, b := range s.Blocks {
		if b.LaunchSpread > .1 || b.Mask == 3 && !b.TimingComparable {
			g.Eligible = false
		}
		for k, v := range b.Sides {
			if v.Planned == 0 {
				continue
			}
			if v.FullWidth <= 0 || v.Unresolved > 0 || v.Drain <= 0 || s.Profile == "simulate" && v.Audited != v.Planned {
				g.Eligible = false
			}
			if b.Kind == "solo" {
				solo[k] = append(solo[k], v.Drain)
				continue
			}
			paired[k] = append(paired[k], v.Drain)
			group := k ^ b.Swap
			drain[group] = append(drain[group], v.Drain)
			for _, r := range v.Rows {
				if r.Grading <= 0 {
					g.Eligible = false
					continue
				}
				grade[group] = append(grade[group], r.Grading)
				grades = append(grades, r.Grading)
			}
		}
	}
	for k := range 2 {
		if len(grade[k]) == 0 || len(solo[k]) != 2 || len(paired[k]) != 4 {
			g.Eligible = false
			return &g
		}
		g.Solo[k] = median(solo[k])
		g.Paired[k] = median(paired[k])
		if g.Solo[k] <= 0 {
			g.Eligible = false
			return &g
		}
		g.Slowdown[k] = g.Paired[k]/g.Solo[k] - 1
		g.Eligible = g.Eligible && g.Slowdown[k] <= .15
	}
	skew := func(xs [2][]float64) float64 { x, y := median(xs[0]), median(xs[1]); return max(x, y)/min(x, y) - 1 }
	g.GradeSkew = skew(grade)
	g.DrainSkew = skew(drain)
	_, p95 := quantiles(grades)
	g.GradeP95 = *p95
	g.Eligible = g.Eligible && g.GradeSkew <= .1 && g.DrainSkew <= .1 && *p95 <= 2
	return &g
}

type pairedRate struct {
	Width, Planned, Audited, BareAudited, Unresolved, Revised, Recovered, RevisionUnresolved, EventualBare int
	Seconds, RevisionSeconds, AuditedPerHour, BarePerHour, EventualPerHour, EventualBarePerHour            float64
	VsSerial, BareVsSerial, EventualVsSerial                                                               *comparison
}
type sideSummary struct {
	Widths         []pairedRate
	RepeatVsSerial *comparison
}

func pairSample(r pairCell, bare bool) publicRow {
	o := auditedOutcome(publicRow{Outcome: r.Outcome, Audit: r.Audit})
	if bare && o == "pass" && r.Format != "bare" {
		o = "format"
	}
	return publicRow{Outcome: o, TaskDigest: r.TaskID, RequestDigest: r.Workload}
}
func summarizeSide(s pairSummary, k int) sideSummary {
	var totals sideSummary
	if !s.Complete || (s.Profile != "standard" && s.Profile != "standard5") {
		return totals
	}
	var serial, serialBare, serialFinal sample
	for _, w := range []int{1, 2, 4} {
		a := pairedRate{Width: w}
		initial, bare, final, repeat, original := sample{}, sample{}, sample{}, sample{}, sample{}
		for _, b := range s.Blocks {
			if b.Width != w {
				continue
			}
			v := b.Sides[k]
			switch b.Kind {
			case "first":
				a.Planned += v.Planned
				a.Audited += v.Audited
				a.BareAudited += v.BareAudited
				a.Unresolved += v.Unresolved
				a.Seconds += v.Drain
				for _, r := range v.Rows {
					key := cell{b.Seed, r.Task}
					initial[key] = pairSample(r, false)
					bare[key] = pairSample(r, true)
					final[key] = initial[key]
				}
			case "repeat":
				for _, r := range v.Rows {
					key := cell{b.Seed, r.Task}
					repeat[key] = pairSample(r, false)
					original[key] = initial[key]
				}
			case "static":
				a.Revised += v.Planned
				a.Recovered += v.Audited
				a.RevisionUnresolved += v.Unresolved
				a.RevisionSeconds += v.Drain
				a.EventualBare += v.BareAudited
				for _, r := range v.Rows {
					key := cell{b.Seed - 1000, r.Task}
					x := initial[key]
					x.Outcome = pairSample(r, false).Outcome
					final[key] = x
				}
			}
		}
		a.EventualBare += a.BareAudited
		if a.Seconds <= 0 {
			panic("missing first-pass wall")
		}
		a.AuditedPerHour = 3600 * float64(a.Audited) / a.Seconds
		a.BarePerHour = 3600 * float64(a.BareAudited) / a.Seconds
		a.EventualPerHour = 3600 * float64(a.Audited+a.Recovered) / (a.Seconds + a.RevisionSeconds)
		a.EventualBarePerHour = 3600 * float64(a.EventualBare) / (a.Seconds + a.RevisionSeconds)
		if w == 1 {
			serial, serialBare, serialFinal = initial, bare, final
			x := compareCells(original, repeat)
			totals.RepeatVsSerial = &x
		} else {
			x, y, z := compareCells(serial, initial), compareCells(serialBare, bare), compareCells(serialFinal, final)
			a.VsSerial = &x
			a.BareVsSerial = &y
			a.EventualVsSerial = &z
		}
		totals.Widths = append(totals.Widths, a)
	}
	return totals
}
