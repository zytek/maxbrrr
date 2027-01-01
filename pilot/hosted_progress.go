package main

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"maxbrrr/pilot/internal/routecheck"
)

// Create a durable ID before the first billable request. Only local links
// contain stage IDs. The projection lists missing stages explicitly.
type campaignKey struct{}
type intent struct {
	Mode, Build, Schedule, Worker string
	Profile                       string `json:",omitempty"`
}

func profileName(mode string) string {
	switch active {
	case routecheck.Qwen:
		return ""
	case routecheck.NanoZDR:
		if mode == "standard" {
			return "nano-zdr-default-v1"
		}
	case routecheck.Nano:
		if mode == "standard" {
			return "nano-contributor-default-v1"
		}
	case routecheck.CoreWeave:
		if mode == "standard-low" {
			return "qwen4-coreweave-low-v1"
		}
	}
	panic("unsupported hosted profile and schedule")
}

func beginCampaign(ctx context.Context, mode string) context.Context {
	id := stageID() + "-campaign"
	root := stageRoot(id)
	check(os.Mkdir(root, 0700))
	v := intent{Mode: mode, Build: buildID(), Schedule: digest(encode(schedule(mode))), Worker: installedID()}
	v.Profile = profileName(mode)
	atomicRecord(root+"intent", v)
	fmt.Fprintln(os.Stderr, id)
	return context.WithValue(ctx, campaignKey{}, id)
}
func trackStage(ctx context.Context, root, kind string) {
	if id, ok := ctx.Value(campaignKey{}).(string); ok {
		atomicRecord(root+"/owner", id)
		atomicRecord(stageRoot(id)+kind, filepath.Base(root))
	}
}
func campaignProgress(id string) any {
	root := stageRoot(id)
	var p intent
	readRecord(root+"intent", &p)
	hash := regexp.MustCompile("^[a-f0-9]{64}$")
	if p.Profile != profileName(p.Mode) {
		panic("different hosted profile")
	}
	if !isPanel(p.Mode) || !hash.MatchString(p.Build) || !hash.MatchString(p.Worker) || p.Schedule != digest(encode(schedule(p.Mode))) {
		panic("invalid campaign intent")
	}
	m := map[string]any{"Intent": p, "Complete": false}
	ids := map[string]string{}
	screen := "screen"
	if schedule(p.Mode).Effort == "low" {
		screen += "-low"
	}
	gap := false
	for _, stage := range []struct{ name, mode string }{{"Probes", "probes"}, {"Screen", screen}, {"Direct", p.Mode}, {"Static", "static"}} {
		m[stage.name] = nil
		if !exists(root + stage.name) {
			gap = true
			continue
		}
		var child, owner string
		readRecord(root+stage.name, &child)
		if gap || !strings.HasSuffix(child, "-"+stage.mode) {
			panic("invalid stage order")
		}
		readRecord(stageRoot(child)+"owner", &owner)
		if owner != id {
			panic("different campaign")
		}
		ids[stage.name] = child
	}
	if direct := ids["Direct"]; direct != "" && exists(stageRoot(direct)+"campaign") {
		var c struct{ Screen, Static string }
		readRecord(stageRoot(direct)+"campaign", &c)
		var s struct{ Probes string }
		readRecord(stageRoot(c.Screen)+"simple", &s)
		if c.Screen != ids["Screen"] || s.Probes != ids["Probes"] || c.Static != ids["Static"] {
			panic("stage mismatch")
		}
		return struct {
			Intent   intent
			Complete bool
			Campaign campaignProjection
		}{p, true, campaignReport(direct)}
	}
	for name, child := range ids {
		m[name] = reviewStage(child)
	}
	return m
}
