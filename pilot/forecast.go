package main

import (
	"encoding/json"
	"fmt"
	"math"
	"slices"
	"strconv"

	"maxbrrr/pilot/internal/routecheck"
)

const startupSeconds, serviceLimit = 2., 270.

type forecastStage struct {
	Requests, Unknown, Over270 int
	Seconds                    float64
}

type forecastRow struct {
	Seeds, Tasks     int
	Direct, Static   forecastStage
	Unknown, Over270 int
	TotalSeconds     float64
}

// Inputs are already verified public projections. Check pairing and completeness
// without attempting to reconstruct private prompts, outputs or receipts.
func forecastPair(p, c publicReport) {
	legacy := p.Protocol == "hosted-direct-v3" && c.Protocol == "direct-recovery-v2-static"
	current := p.Protocol == "hosted-direct-v6" && c.Protocol == "direct-recovery-v5-static" || p.Protocol == "hosted-direct-v5" && c.Protocol == "direct-recovery-v4-static" || p.Protocol == "hosted-direct-v4" && c.Protocol == "direct-recovery-v3-static" || p.Protocol == protocol && c.Protocol == revisionVersion+"static"
	mode := "challenge5"
	if current && len(p.Blocks) > 0 && p.Blocks[0].Planned == 6 {
		mode = "standard5"
	}
	if p.Effort == "low" {
		mode += "-low"
	}
	plan := schedule(mode)
	// These inputs are public projections without a private campaign ID.
	qwen := p.Model == routecheck.Qwen.Canonical && p.Route == routecheck.Qwen.Tag
	coreweave := p.Model == routecheck.CoreWeave.Canonical && p.Route == routecheck.CoreWeave.Tag && p.Protocol == protocol && mode == "standard5-low" && len(p.Blocks) == 9
	nano := p.Model == routecheck.Nano.Canonical && (p.Route == routecheck.Nano.Tag || p.Route == routecheck.NanoZDR.Tag) && p.Protocol == protocol && mode == "standard5" && len(p.Blocks) == 9
	if (!legacy && !current) || (!qwen && !coreweave && !nano) || p.Effort != plan.Effort || p.Limit != plan.Limit ||
		c.Model != p.Model || c.Route != p.Route || c.Effort != p.Effort || c.Limit != p.Limit ||
		(len(p.Blocks) != 9 && len(p.Blocks) != 15) || len(c.Blocks) != len(p.Blocks) {
		panic("incompatible forecast projections")
	}
	tasks, requests := map[string]string{}, map[cell]string{}
	for i, b := range p.Blocks {
		child := c.Blocks[i]
		selectedRows := selected(b)
		if b.Seed != plan.First+i/3 || b.Width != plan.Orders[i/3][i%3] || b.Planned != len(plan.Names) ||
			child.Seed != b.Seed+1000 || child.Width != b.Width || child.Planned != len(selectedRows) {
			panic("forecast block mismatch")
		}
		for _, block := range []publicBlock{b, child} {
			if !block.Complete || len(block.Attempts) != block.Planned || current && (block.Status != "completed" || block.Drain <= 0 || block.Drain < block.Seconds) {
				panic("incomplete forecast block")
			}
			for _, r := range block.Attempts {
				if p.Protocol == protocol && r.AllowanceSeconds != int(serviceLimit) || !knownStatus(r.Outcome) || r.Outcome == "absent" || r.TaskDigest == "" || r.RequestDigest == "" || r.Grading < 0 ||
					(r.SourceFormat != "absent" && r.SourceFormat != "bare" && r.SourceFormat != "fenced") ||
					r.Usage != nil && (r.Usage.Out < 0 || r.Usage.Out > p.Limit) {
					panic("invalid forecast observation")
				}
			}
		}
		for j, r := range b.Attempts {
			k := cell{b.Seed, r.Task}
			if r.Task != plan.Names[j] || tasks[r.Task] != "" && tasks[r.Task] != r.TaskDigest || requests[k] != "" && requests[k] != r.RequestDigest {
				panic("different forecast task or original request")
			}
			tasks[r.Task], requests[k] = r.TaskDigest, r.RequestDigest
		}
		for j, r := range child.Attempts {
			if parent := selectedRows[j]; r.Task != parent.Task || r.TaskDigest != parent.TaskDigest {
				panic("revision does not match eligible original")
			}
		}
	}
}

// Each block drains before the next starts. A worker remains occupied while
// grading. Assume the supplied per-stream rate for the requested width even
// during ramp-up and drain. Do not truncate work at the request deadline.
func forecastBlocks(blocks []publicBlock, rates map[int]float64, limit, tasks int) forecastStage {
	var stage forecastStage
	for _, b := range blocks {
		lanes := make([]float64, b.Width)
		for _, r := range b.Attempts {
			if tasks == 6 && (r.Task == "envelope" || r.Task == "algorithm") {
				continue
			}
			tokens := limit
			if r.Usage == nil || r.Usage.Out == 0 {
				stage.Unknown++
			} else {
				tokens = r.Usage.Out
			}
			service := startupSeconds + float64(tokens)/rates[b.Width]
			if service > serviceLimit {
				stage.Over270++
			}
			stage.Requests++
			lanes[slices.Index(lanes, slices.Min(lanes))] += service + r.Grading
		}
		stage.Seconds += slices.Max(lanes)
	}
	return stage
}

func forecastRows(p, c publicReport, rates map[int]float64) []forecastRow {
	forecastPair(p, c)
	for _, w := range []int{1, 2, 4} {
		if v := rates[w]; !(v > 0) || math.IsInf(v, 0) || math.IsInf(float64(2*len(p.Blocks)*p.Blocks[0].Planned*p.Limit)/v, 0) {
			panic("expected positive finite per-stream rates")
		}
	}
	var rows []forecastRow
	for _, seeds := range []int{3, 5} {
		if len(p.Blocks) < seeds*3 {
			break
		}
		for _, tasks := range []int{8, 6} {
			if tasks > p.Blocks[0].Planned {
				continue
			}
			a := forecastBlocks(p.Blocks[:seeds*3], rates, p.Limit, tasks)
			b := forecastBlocks(c.Blocks[:seeds*3], rates, p.Limit, tasks)
			rows = append(rows, forecastRow{seeds, tasks, a, b, a.Unknown + b.Unknown, a.Over270 + b.Over270, a.Seconds + b.Seconds})
		}
	}
	return rows
}

func forecast(args []string) {
	if len(args) != 5 {
		panic("forecast ORIGINAL STATIC C1_RATE C2_RATE C4_RATE")
	}
	var p, c publicReport
	a, b := []byte(read(args[0])), []byte(read(args[1]))
	check(json.Unmarshal(a, &p))
	check(json.Unmarshal(b, &c))
	rates := map[int]float64{}
	for i, w := range []int{1, 2, 4} {
		v, err := strconv.ParseFloat(args[i+2], 64)
		check(err)
		rates[w] = v
	}
	fmt.Println(string(encode(map[string]any{
		"Version": "schedule-fit-v1", "Parent": parsedID(a), "Child": parsedID(b), "Effort": p.Effort,
		"Rates": rates, "StartupSeconds": startupSeconds, "RequestLimitSeconds": serviceLimit,
		"Scope":   "Sensitivity only. Fixed hosted outputs, grades and revisions. Unknown tokens use cap. No timeouts applied. Excludes simple screen, admission, audits and orchestration.",
		"Results": forecastRows(p, c, rates),
	})))
}
