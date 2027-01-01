package main

// Diagnostics and repeat controls are deliberately separate from first-pass
// quality. Rates charge the endpoint's full block drain, including audits.
type dualGate struct {
	WorkMatched                            bool
	SoloTokens, PairedTokens, MissingUsage [2]int
	Eligible                               bool
	Solo, Paired, Slowdown                 [2]float64
	GradeP95, GradeSkew, DrainSkew         float64
}

func diagnose(s pairSummary) *dualGate {
	if !s.Complete || (s.Profile != "simulate" && s.Profile != "check") {
		return nil
	}
	g := dualGate{Eligible: true, WorkMatched: true}
	type key struct {
		side int
		task string
	}
	ref := map[key][]pairCell{}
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
				g.SoloTokens[k] += v.ReportedOutputTokens
			} else {
				g.PairedTokens[k] += v.ReportedOutputTokens
			}
			g.MissingUsage[k] += v.MissingUsage
			if s.Profile == "check" {
				for _, r := range v.Rows {
					key := key{k, r.Task}
					if r.Usage == nil || r.Usage.Out <= 0 || r.OverBudget {
						g.WorkMatched = false
						continue
					}
					for _, a := range ref[key] {
						if !matchedVolume(a, r) {
							g.WorkMatched = false
						}
					}
					ref[key] = append(ref[key], r)
				}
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
	g.Eligible = g.Eligible && g.WorkMatched && g.GradeSkew <= .1 && g.DrainSkew <= .1 && *p95 <= 2
	return &g
}

type pairedRate struct {
	Width, Planned, Audited, BareAudited, Unresolved, Revised, Recovered, RevisionUnresolved, EventualBare int
	Seconds, RevisionSeconds                                                                               float64
	AuditedPerHour, BarePerHour, EventualPerHour, EventualBarePerHour                                      *float64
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
	if !s.FirstComplete || (s.Profile != "standard" && s.Profile != "standard5") {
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
				if !s.RepeatComplete {
					continue
				}
				for _, r := range v.Rows {
					key := cell{b.Seed, r.Task}
					repeat[key] = pairSample(r, false)
					original[key] = initial[key]
				}
			case "static":
				if !s.RecoveryComplete {
					continue
				}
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
		rate := func(n int, seconds float64) *float64 { v := 3600 * float64(n) / seconds; return &v }
		if s.FirstTiming {
			a.AuditedPerHour = rate(a.Audited, a.Seconds)
			a.BarePerHour = rate(a.BareAudited, a.Seconds)
		}
		if s.RecoveryTiming {
			a.EventualPerHour = rate(a.Audited+a.Recovered, a.Seconds+a.RevisionSeconds)
			a.EventualBarePerHour = rate(a.EventualBare, a.Seconds+a.RevisionSeconds)
		}
		if w == 1 {
			serial, serialBare, serialFinal = initial, bare, final
			x := compareCells(original, repeat)
			if s.RepeatComplete {
				totals.RepeatVsSerial = &x
			}
		} else {
			x, y, z := compareCells(serial, initial), compareCells(serialBare, bare), compareCells(serialFinal, final)
			a.VsSerial = &x
			a.BareVsSerial = &y
			if s.RecoveryComplete {
				a.EventualVsSerial = &z
			}
		}
		totals.Widths = append(totals.Widths, a)
	}
	return totals
}

// A drained stage can have usable correctness observations without valid
// comparative timing. Never promote a sparse repair to a full-width trial.
func assessTiming(s *pairSummary) {
	s.FirstComplete = true
	s.FirstTiming = true
	standard := s.Profile == "standard" || s.Profile == "standard5"
	s.RepeatComplete = standard
	s.RecoveryComplete = standard
	repeatOK, revisionOK := true, true
	for _, b := range s.Blocks {
		switch b.Kind {
		case "static":
			s.RecoveryComplete = s.RecoveryComplete && b.Complete
			for _, v := range b.Sides {
				revisionOK = revisionOK && v.Unresolved+v.OverBudget == 0
			}
		case "repeat":
			s.RepeatComplete = s.RepeatComplete && b.Complete
			repeatOK = repeatOK && b.TimingComparable
		default:
			s.FirstComplete = s.FirstComplete && b.Complete
			s.FirstTiming = s.FirstTiming && b.Complete && (b.Mask != 3 || b.TimingComparable)
		}
	}
	if s.Profile == "check" || s.Profile == "simulate" {
		s.FirstTiming = s.FirstTiming && s.Gate != nil && s.Gate.Eligible
	}
	s.RecoveryTiming = s.FirstTiming && s.RecoveryComplete && revisionOK
	s.TimingEligible = s.Complete && s.FirstTiming && repeatOK && (!standard || s.RecoveryTiming)
}

// Compare every pair, including the extremes, independent of visit order.
func matchedVolume(a, b pairCell) bool {
	if a.Usage == nil || b.Usage == nil {
		return false
	}
	x, y := float64(a.Usage.Out), float64(b.Usage.Out)
	u, v := a.Usage.Prompt.Cached, b.Usage.Prompt.Cached
	cacheMatch := u == nil && v == nil || u != nil && v != nil && *u == *v
	return cacheMatch && min(x, y) > 0 && max(x, y) <= 1.05*min(x, y) && a.Usage.In == b.Usage.In && a.Outcome == b.Outcome && a.Audit == b.Audit
}
