package main

import (
	"context"
	"fmt"
	"maxbrrr/pilot/internal/routecheck"
	"os"
	"strings"
	"time"
)

func usageError() {
	fmt.Fprintln(os.Stderr, "use inspect, policy CHILD_ID PARENT_AUDIT CHILD_AUDIT, recover RUN_ID, compare REPORT [REPEAT...], replay RUN_ID, validate, load, paired, audit [RUN_ID...], profile [ATTEMPT], report RUN_ID [AUDIT] or hosted.sh {smoke|screen|core|low|lowrest|lowall|challenge|challenge-low|challenge5|challenge5-low}")
	os.Exit(2)
}
func main() {
	started := time.Now()
	if len(os.Args) < 2 || os.Args[1] == "report" && (len(os.Args) < 3 || len(os.Args) > 4) {
		usageError()
	}
	if os.Args[1] == "inspect" {
		check(routecheck.Check(context.Background()))
		fmt.Println(routecheck.Canonical, routecheck.Tag, "catalog verified")
		return
	}
	if os.Args[1] != "policy" && os.Args[1] != "report" && os.Args[1] != "replay" && os.Args[1] != "compare" {
		preflight()
	}
	switch os.Args[1] {
	case "core", "smoke", "screen", "screen-low", "low", "lowrest", "lowall", "challenge", "challenge-low", "challenge5", "challenge5-low":
		hosted(context.Background(), os.Args[1])
	case "campaign":
		if len(os.Args) != 3 || !strings.HasPrefix(os.Args[2], "challenge") {
			usageError()
		}
		p := schedule(os.Args[2])
		ctx, stop := context.WithDeadline(context.Background(), started.Add(6*time.Hour))
		defer stop()
		screen := "screen"
		if p.Effort == "low" {
			screen = "screen-low"
		}
		quick, cancel := context.WithDeadline(ctx, started.Add(30*time.Minute))
		hosted(quick, screen)
		cancel()
		id := hosted(ctx, os.Args[2])
		recoverPanel(ctx, id, false)
		fmt.Fprintf(os.Stderr, "campaign completed %.3fs\n", time.Since(started).Seconds())
	case "recover", "recovery-study":
		if len(os.Args) != 3 {
			usageError()
		}
		recoverPanel(context.Background(), os.Args[2], os.Args[1] == "recovery-study")
	case "policy":
		if len(os.Args) != 5 {
			usageError()
		}
		policy(os.Args[2], os.Args[3], os.Args[4])
	case "compare":
		if len(os.Args) < 3 {
			usageError()
		}
		summarize(os.Args[2:])
	case "regrade":
		if len(os.Args) != 4 {
			usageError()
		}
		regrade(os.Args[2], os.Args[3])
	case "replay":
		if len(os.Args) != 3 {
			usageError()
		}
		replay(os.Args[2], 1)
	case "profile":
		arg := ""
		if len(os.Args) > 2 {
			arg = os.Args[2]
		}
		profile(arg)
	case "report":
		path := ""
		if len(os.Args) > 3 {
			path = os.Args[3]
		}
		fmt.Println(string(encode(report(os.Args[2], path))))
	case "audit":
		if !audit(os.Args[2:]) {
			os.Exit(1)
		}
	case "paired":
		if !paired() {
			os.Exit(1)
		}
	case "load":
		if !loadTest() {
			os.Exit(1)
		}
	case "validate":
		if !validate(os.Stdout) {
			os.Exit(1)
		}
	default:
		usageError()
	}
}
