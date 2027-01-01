package main

import (
	"math"
	"testing"

	"maxbrrr/pilot/internal/routecheck"
)

func TestForecastRefill(t *testing.T) {
	row := func(n int, grade float64) publicRow { return publicRow{Usage: &usage{Out: n}, Grading: grade} }
	blocks := []publicBlock{
		// Durations 13, 3, 5, 6. The faster lane takes both later requests.
		{Width: 2, Attempts: []publicRow{row(10, 1), row(1, 0), row(2, 1), row(4, 0)}},
		// Grade extending past 270 is distinct from a service deadline.
		{Width: 4, Attempts: []publicRow{row(536, 2), row(538, 0), {}, row(0, 1)}},
	}
	got := forecastBlocks(blocks, map[int]float64{2: 1, 4: 2}, 600, 8)
	if got != (forecastStage{Requests: 8, Unknown: 2, Over270: 3, Seconds: 14 + 303}) {
		t.Fatal(got)
	}
}

func syntheticForecast() (publicReport, publicReport) {
	d := schedule("challenge5-low")
	p := publicReport{Protocol: "hosted-direct-v3", Model: active.Canonical, Route: active.Tag, Effort: d.Effort, Limit: d.Limit}
	c := p
	c.Protocol = "direct-recovery-v2-static"
	for i, order := range d.Orders {
		for _, w := range order {
			b := publicBlock{Seed: d.First + i, Width: w, Complete: true, Planned: len(d.Names)}
			r := publicBlock{Seed: b.Seed + 1000, Width: w, Complete: true}
			for _, name := range d.Names {
				x := publicRow{Task: name, AuditDigest: digest([]byte("audit-" + name)), AllowanceSeconds: 270, TaskDigest: digest([]byte(name)), RequestDigest: "original", Usage: &usage{Out: 10}, Outcome: "pass", SourceFormat: "bare"}
				if name == "algorithm" {
					x.Outcome, x.SourceFormat = "length", "absent"
				}
				if name == "repair" || name == "envelope" {
					x.Outcome = "wrong"
					y := x
					y.RequestDigest = "revision"
					r.Attempts = append(r.Attempts, y)
					r.Planned++
				}
				b.Attempts = append(b.Attempts, x)
			}
			p.Blocks = append(p.Blocks, b)
			c.Blocks = append(c.Blocks, r)
		}
	}
	return p, c
}

func TestForecastPanels(t *testing.T) {
	p, c := syntheticForecast()
	rates := map[int]float64{1: 10, 2: 10, 4: 10}
	rows := forecastRows(p, c, rates)
	if len(rows) != 4 || rows[0].Direct.Requests != 72 || rows[0].Static.Requests != 18 || rows[0].TotalSeconds != 3*(8+4+2+2+1+1)*3 ||
		rows[3].Direct.Requests != 90 || rows[3].Static.Requests != 15 || rows[3].TotalSeconds != 5*(6+3+2+1+1+1)*3 {
		t.Fatal(rows)
	}
	p.Protocol, c.Protocol = "hosted-direct-v4", "direct-recovery-v3-static"
	p.Blocks, c.Blocks = p.Blocks[:9], c.Blocks[:9]
	for _, blocks := range [][]publicBlock{p.Blocks, c.Blocks} {
		for i := range blocks {
			blocks[i].Status, blocks[i].Drain = "completed", 1
		}
	}
	if got := forecastRows(p, c, rates); len(got) != 2 || got[0] != rows[0] || got[1] != rows[1] {
		t.Fatal(got)
	}
}

func TestForecastRejectsMismatches(t *testing.T) {
	for name, edit := range map[string]func(*publicReport, *publicReport, map[int]float64){
		"fresh":        func(_, c *publicReport, _ map[int]float64) { c.Protocol = "direct-recovery-v2-fresh" },
		"effort":       func(_, c *publicReport, _ map[int]float64) { c.Effort = "high" },
		"missing":      func(_, c *publicReport, _ map[int]float64) { c.Blocks[14].Attempts = nil },
		"wrong order":  func(p, _ *publicReport, _ map[int]float64) { p.Blocks[0].Width = 1 },
		"duplicate":    func(_, c *publicReport, _ map[int]float64) { b := c.Blocks[0]; b.Attempts[1] = b.Attempts[0] },
		"drift":        func(p, _ *publicReport, _ map[int]float64) { p.Blocks[2].Attempts[0].RequestDigest = "other" },
		"invalid rate": func(_, _ *publicReport, r map[int]float64) { r[2] = math.NaN() },
	} {
		t.Run(name, func(t *testing.T) {
			p, c := syntheticForecast()
			r := map[int]float64{1: 1, 2: 2, 4: 4}
			edit(&p, &c, r)
			defer func() {
				if recover() == nil {
					t.Fatal("mismatch accepted")
				}
			}()
			forecastRows(p, c, r)
		})
	}
}

func TestStandardPanel(t *testing.T) {
	for _, suffix := range []string{"", "-low", "5", "5-low"} {
		name := "standard" + suffix
		s, d := schedule(name), schedule("challenge"+suffix)
		if !isPanel(name) || seriesMode("test-"+name) != name || len(s.Names) != 6 || len(d.Names) != 8 {
			t.Fatal(name)
		}
		d.Names = []string{d.Names[0], d.Names[1], d.Names[4], d.Names[5], d.Names[6], d.Names[7]}
		if string(encode(s)) != string(encode(d)) {
			t.Fatal("unmatched subset")
		}
	}
	p, c := syntheticForecast()
	p.Protocol = protocol
	c.Protocol = revisionVersion + "static"
	for i := range p.Blocks {
		b, r := &p.Blocks[i], &c.Blocks[i]
		b.Attempts = append(b.Attempts[:2], b.Attempts[4:]...)
		b.Planned = 6
		r.Attempts = r.Attempts[:1]
		r.Planned = 1
		b.Status, r.Status = "completed", "completed"
		b.Drain, r.Drain = 1, 1
	}
	rows := forecastRows(p, c, map[int]float64{1: 60, 2: 45, 4: 30})
	if len(rows) != 2 || rows[0].Direct.Requests != 54 || rows[1].Direct.Requests != 90 || rows[0].Tasks != 6 {
		t.Fatal(rows)
	}
}

func TestNanoProjectionPair(t *testing.T) {
	p, c := syntheticForecast()
	p.Protocol, c.Protocol = protocol, revisionVersion+"static"
	d := schedule("standard")
	for _, s := range []*publicReport{&p, &c} {
		s.Model, s.Route, s.Effort = routecheck.Nano.Canonical, routecheck.Nano.Tag, d.Effort
		s.Blocks = s.Blocks[:9]
		for i := range s.Blocks {
			b := &s.Blocks[i]
			b.Width, b.Status, b.Drain = d.Orders[i/3][i%3], "completed", 1
			if s == &p {
				b.Attempts = append(b.Attempts[:2], b.Attempts[4:]...)
			} else {
				b.Attempts = b.Attempts[:1]
			}
			b.Planned = len(b.Attempts)
		}
	}
	forecastPair(p, c)
	c.Route = routecheck.Qwen.Tag
	defer func() {
		if recover() == nil {
			t.Fatal("mixed routes accepted")
		}
	}()
	forecastPair(p, c)
}

func TestPairedSensitivity(t *testing.T) {
	p, c := syntheticForecast()
	p.Protocol = protocol
	c.Protocol = revisionVersion + "static"
	for i := range p.Blocks {
		b, r := &p.Blocks[i], &c.Blocks[i]
		b.Status, r.Status = "completed", "completed"
		b.Drain, r.Drain = 10, 2
		b.AtWidth, b.MeasuredPeak = 4, b.Width
		for j := range b.Attempts {
			b.Attempts[j].Audit = "pass"
		}
		r.Attempts[0].Outcome, r.Attempts[0].Audit = "pass", "pass"
		if b.Width == 4 && b.Seed == 302 {
			r.Attempts[0].Audit = "wrong"
		}
		if b.Width == 2 && b.Seed == 301 {
			b.Attempts[4].Audit = "pending"
		}
	}
	got := sensitivities(p, c)
	if len(got) != 8 || got[0].Paired.Unresolved != 1 || got[0].OmitSeed[0].Unknown != 0 || got[1].Parallel.Audited != 15 {
		t.Fatal(got[0])
	}
	row := got[3]
	if row.Paired.OnlyFirst != 1 || row.Paired.OnlySecond != 0 || row.OmitSeed[1].Net != 0 || row.OmitSeed[0].Net != -1 || row.OmitTask[0].Net != 0 || row.Parallel.Seconds != 36 || row.Parallel.Audited != 17 || row.Serial.Audited != 18 {
		t.Fatal(row)
	}
	if got[7].Parallel.Planned != 40 || got[7].Parallel.Audited != 29 {
		t.Fatal(got[7])
	}
}

func TestPrimaryAndAuditedComparison(t *testing.T) {
	p, _ := syntheticForecast()
	for i := range p.Blocks {
		b := &p.Blocks[i]
		b.MeasuredPeak = b.Width
		b.Seconds, b.AtWidth = 10, 4
		for j := range b.Attempts {
			b.Attempts[j].Audit = "pass"
		}
		if b.Width == 1 && b.Seed == 301 {
			b.Attempts[4].Audit = "wrong"
		}
		if b.Width == 2 && b.Seed == 302 {
			b.Attempts[4].Audit = "pending"
		}
	}
	s, base := aggregate(p, nil)
	serial, wide := s.Results[0], s.Results[1]
	if serial.Audited != 24 || serial.Delivered != 25 || serial.AuditedPerHour != 1728 || serial.DeliveredPerHour != 1800 || wide.VsSerial.Both != 25 || wide.AuditedVsSerial.Both != 23 || wide.AuditedVsSerial.Unresolved != 1 || wide.AuditedVsSerial.OnlySecond != 1 {
		t.Fatal(s)
	}
	repeat, _ := aggregate(p, base)
	if repeat.Results[1].AuditedVsOriginal.Unresolved != 1 {
		t.Fatal(repeat)
	}
}

func TestCompareHoldoutIdentity(t *testing.T) {
	p, c := syntheticForecast()
	p.Blocks[0].Attempts[0].Audit = "pass"
	c.Blocks[0].Attempts[0].Audit = "wrong"
	checkHoldouts(p, c)
	for _, changed := range []string{"", "other"} {
		t.Run("holdout-"+changed, func(t *testing.T) {
			c.Blocks[0].Attempts[0].AuditDigest = changed
			defer func() {
				if recover() == nil {
					t.Fatal("mismatched audit accepted")
				}
			}()
			checkHoldouts(p, c)
		})
	}
}
