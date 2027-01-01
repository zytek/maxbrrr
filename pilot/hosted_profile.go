package main

import (
	"strings"
	"time"

	"maxbrrr/pilot/internal/probes"
	"maxbrrr/pilot/internal/routecheck"
)

// CLI processes run a single campaign or replay one route. Selection happens
// before admission. Only explicit billable commands can opt in to sharing.
func selectProfile(args []string) {
	switch args[0] {
	case "coreweave-low", "inspect-coreweave":
		if len(args) != 1 {
			usageError()
		}
		active = routecheck.CoreWeave
	case "nano-zdr", "inspect-nano-zdr":
		if len(args) != 1 {
			usageError()
		}
		active = routecheck.NanoZDR
	case "nano-default", "inspect-nano":
		if len(args) != 1 {
			usageError()
		}
		active = routecheck.Nano
	case "retry-429", "retry-missing", "review-run", "campaign-report", "replay", "policy", "report", "regrade":
		if len(args) > 1 && strings.Contains(args[1], "-nanozdr-") {
			active = routecheck.NanoZDR
		} else if len(args) > 1 && strings.Contains(args[1], "-nano-") {
			active = routecheck.Nano
		} else if len(args) > 1 && strings.Contains(args[1], "-coreweave-") {
			active = routecheck.CoreWeave
		}
	}
}
func stageID() string {
	id := time.Now().UTC().Format("20060102T150405.000000Z")
	if active == routecheck.Nano {
		return id + "-nano"
	}
	if active == routecheck.NanoZDR {
		return id + "-nanozdr"
	}
	if active == routecheck.CoreWeave {
		return id + "-coreweave"
	}
	return id
}
func probeVersion() string {
	if active.IsNano() {
		return "nano-default-probes-v2"
	}
	return probes.Version
}
