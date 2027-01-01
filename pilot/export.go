package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"math"
	"maxbrrr/pilot/internal/probes"
	"maxbrrr/pilot/internal/routecheck"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"time"
)

// A review candidate only. No path, session ID, remote response text, or
// provider-generated identifier crosses the projection boundary.
type probeSeries struct {
	Protocol, Model, Route string
	Seconds                float64
	Attempts               []observation
}
type campaignProjection struct {
	Version                        string
	SimpleSeconds, CampaignSeconds float64
	Probes                         probeSeries
	Screen, Direct, Static         publicReport
	Policy                         []delivery
	Sensitivity                    []sensitivity
}

func stageRoot(id string) string {
	if filepath.Base(id) != id || strings.HasPrefix(id, ".") || id == "" {
		panic("expected private stage ID")
	}
	return "../.local/v2/" + id + "/"
}
func checkedProbes(root string) probeSeries {
	var s probeSeries
	check(json.Unmarshal([]byte(read(root+"summary")), &s))
	plans := probes.Plans()
	if s.Protocol != probes.Version || s.Route != routecheck.Tag || s.Model != canonical || s.Seconds <= 0 || len(s.Attempts) != len(plans) {
		panic("invalid probe series")
	}
	var elapsed float64
	for i, p := range plans {
		o := s.Attempts[i]
		base := fmt.Sprintf("%s%d-%s", root, p.Seed, p.Kind)
		if o.Plan != p || o.RequestDigest != digest(p.Body()) || read(base+".request") != string(p.Body()) || parsedID([]byte(read(base+".result"))) != parsedID(encode(o)) || o.Service <= 0 || !slices.Contains([]string{"pass", "length", "incomplete", "protocol", "provider_error", "transport", "http"}, o.Outcome) {
			panic("invalid probe record")
		}
		elapsed += o.Service
		if o.Outcome == "transport" || o.Outcome == "http" {
			continue
		}
		if o.HTTP != 200 {
			panic("unexpected probe status")
		}
		raw, e := os.ReadFile(base + ".stream")
		check(e)
		v := p.Read(bytes.NewReader(raw), time.Now())
		if v.Outcome != o.Outcome || v.Provider != o.Provider || v.Model != o.Model || v.StreamError != o.StreamError || v.Capped != o.Capped || !reflect.DeepEqual(v.Usage, o.Usage) {
			panic("probe replay mismatch")
		}
		if o.Outcome == "pass" && o.Usage != nil && o.Usage.Out != nil && *o.Usage.Out > 0 {
			if o.TokensPerSecond == nil || math.Abs(*o.TokensPerSecond-float64(*o.Usage.Out)/o.Service) > 1e-6 {
				panic("invalid probe rate")
			}
		} else if o.TokensPerSecond != nil {
			panic("unexpected probe rate")
		}
	}
	if elapsed > s.Seconds+1e-6 {
		panic("probe series too short")
	}
	return s
}
func checkedStage(id string) (publicReport, float64) {
	root := stageRoot(id)
	p := report(id, root+"audit")
	if parsedID([]byte(read(root+"summary"))) != projectionID(p) {
		panic("changed stage summary")
	}
	var elapsed float64
	for _, b := range p.Blocks {
		if !b.Complete {
			panic("incomplete campaign block")
		}
		for _, r := range b.Attempts {
			if r.Audit == "pending" {
				panic("missing holdout")
			}
		}
		elapsed += b.Drain
	}
	return p, elapsed
}
func campaignReport(id string) campaignProjection {
	root := stageRoot(id)
	var c struct {
		Screen, Direct, Static string
		Seconds                float64
	}
	check(json.Unmarshal([]byte(read(root+"campaign")), &c))
	if id != c.Direct || !isPanel(seriesMode(id)) || !strings.HasSuffix(c.Static, "-static") || read(stageRoot(c.Static)+"parent") != id {
		panic("campaign linkage mismatch")
	}
	var s struct {
		Probes, Screen string
		Seconds        float64
	}
	check(json.Unmarshal([]byte(read(stageRoot(c.Screen)+"simple")), &s))
	if s.Screen != c.Screen || !strings.HasSuffix(s.Probes, "-probes") || !slices.Contains([]string{"screen", "screen-low"}, seriesMode(s.Screen)) {
		panic("screen linkage mismatch")
	}
	tests := checkedProbes(stageRoot(s.Probes))
	screen, screenWall := checkedStage(s.Screen)
	direct, directWall := checkedStage(id)
	static, staticWall := checkedStage(c.Static)
	if s.Seconds < tests.Seconds+screenWall || s.Seconds > 1800 || c.Seconds < s.Seconds+directWall+staticWall || c.Seconds > 21600 || screen.Effort != direct.Effort {
		panic("inconsistent campaign timing or effort")
	}
	checkHoldouts(screen, direct, static)
	out := campaignProjection{Version: "direct-campaign-v1", SimpleSeconds: s.Seconds, CampaignSeconds: c.Seconds, Probes: tests, Screen: screen, Direct: direct, Static: static, Sensitivity: sensitivities(direct, static)}
	for _, n := range []int{3, 5} {
		if len(direct.Blocks) < 3*n {
			break
		}
		for _, w := range []int{1, 2, 4} {
			out.Policy = append(out.Policy, joined(direct, static, n, w))
		}
	}
	return out
}
