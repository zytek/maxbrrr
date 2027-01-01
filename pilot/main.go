package main

import (
	"context"
	"fmt"
	"os"
	"strconv"
	"time"
)

func usageError() {
	fmt.Fprintln(os.Stderr, "use campaign-report DIRECT_ID, sensitivity ORIGINAL STATIC, forecast ORIGINAL STATIC C1_RATE C2_RATE C4_RATE, bundle CONTROL_ID REPLICATE, reference CONTROL_ID, revision-bundle CONTROL_ID, reference-report CONTROL_ID [CONTROL_ID...], inspect, inspect-coreweave, coreweave-low, inspect-nano, inspect-nano-zdr, nano-zdr, nano-default, regrade RUN_ID PROJECTION, simple {low|high}, campaign {standard|challenge}[5][-low], policy CHILD_ID PARENT_AUDIT CHILD_AUDIT, recover RUN_ID, compare REPORT [REPEAT...], replay RUN_ID, validate, controls, load, mixed, paired, audit [RUN_ID...], profile [ATTEMPT], report RUN_ID [AUDIT] or hosted.sh {smoke|screen|core|low|lowrest|lowall|challenge|challenge-low|challenge5|challenge5-low}")
	os.Exit(2)
}
func main() {
	started := time.Now()
	if len(os.Args) < 2 || os.Args[1] == "report" && (len(os.Args) < 3 || len(os.Args) > 4) {
		usageError()
	}
	selectProfile(os.Args[1:])
	if os.Args[1] == "review-run" {
		if len(os.Args) == 4 {
			result := bindCheck(pairReport(os.Args[2]), pairReport(os.Args[3]))
			fmt.Println(string(encode(result)))
			if !result.HardwareTimingEligible {
				os.Exit(1)
			}
			return
		}
		if len(os.Args) != 3 {
			usageError()
		}
		fmt.Println(string(encode(reviewRun(os.Args[2]))))
		return
	}
	if os.Args[1] == "reference-report" {
		fmt.Println(string(encode(externalReport(os.Args[2:]))))
		return
	}
	if os.Args[1] == "campaign-report" {
		if len(os.Args) != 3 {
			usageError()
		}
		fmt.Println(string(encode(campaignReport(os.Args[2]))))
		return
	}
	if os.Args[1] == "sensitivity" {
		if len(os.Args) != 4 {
			usageError()
		}
		sensitivityReport(os.Args[2], os.Args[3])
		return
	}
	if os.Args[1] == "forecast" {
		forecast(os.Args[2:])
		return
	}
	if os.Args[1] == "revision-bundle" {
		if len(os.Args) != 3 {
			usageError()
		}
		revisionBundle(os.Args[2])
		return
	}
	if os.Args[1] == "bundle" {
		if len(os.Args) != 4 {
			usageError()
		}
		n, e := strconv.Atoi(os.Args[3])
		check(e)
		bundle(os.Args[2], n)
		return
	}
	if os.Args[1] == "inspect" || os.Args[1] == "inspect-nano" || os.Args[1] == "inspect-nano-zdr" || os.Args[1] == "inspect-coreweave" {
		window, e := active.Lookup(context.Background())
		check(e)
		check(window.Validate(payload(load("repair"), 301, "high", 24576)))
		fmt.Println(active.Canonical, active.Tag, "catalog verified")
		return
	}
	if os.Args[1] != "policy" && os.Args[1] != "report" && os.Args[1] != "replay" && os.Args[1] != "compare" {
		preflight()
	}
	switch os.Args[1] {
	case "pair":
		if len(os.Args) < 3 || (os.Args[2] == "simulate" && len(os.Args) != 3) || (os.Args[2] != "simulate" && len(os.Args) != 4) {
			usageError()
		}
		file := ""
		if len(os.Args) == 4 {
			file = os.Args[3]
		}
		id := startPair(os.Args[2], file, started)
		s := pairReport(id)
		fmt.Println(string(encode(s)))
		if !s.TimingEligible {
			os.Exit(1)
		}
	case "standard", "standard-low", "standard5", "standard5-low", "core", "smoke", "screen", "screen-low", "low", "lowrest", "lowall", "challenge", "challenge-low", "challenge5", "challenge5-low":
		hosted(context.Background(), os.Args[1])
	case "simple":
		if len(os.Args) != 3 || os.Args[2] != "low" && os.Args[2] != "high" {
			usageError()
		}
		simple(context.Background(), started, os.Args[2])
	case "retry-429", "retry-missing":
		if len(os.Args) != 3 {
			usageError()
		}
		ctx, cancel := context.WithTimeout(context.Background(), 90*time.Minute)
		defer cancel()
		suffix := "-retry429"
		if os.Args[1] == "retry-missing" {
			suffix = "-retrymissing"
		}
		retryCampaign(ctx, os.Args[2], stageID()+suffix, true)
	case "coreweave-low":
		campaign(started, "standard-low")
	case "nano-default", "nano-zdr":
		campaign(started, "standard")
	case "campaign":
		if len(os.Args) != 3 || !isPanel(os.Args[2]) {
			usageError()
		}
		campaign(started, os.Args[2])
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
	case "reference":
		if len(os.Args) != 3 {
			usageError()
		}
		if !reference(os.Args[2]) {
			os.Exit(1)
		}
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
		if !audit(context.Background(), os.Stdout, os.Args[2:]) {
			os.Exit(1)
		}
	case "positives":
		if !positiveControls() {
			os.Exit(1)
		}
	case "controls":
		if !controls() {
			os.Exit(1)
		}
	case "mixed":
		groups := []string{"repair-packing-sql", "parser-simulation-sql"}
		ok := loadTest(groups...)
		for _, group := range groups {
			ok = paired(group) && ok
		}
		if !ok {
			os.Exit(1)
		}
	case "paired":
		if !paired("algorithm") {
			os.Exit(1)
		}
	case "load":
		if !loadTest("simulation", "ledger", "algorithm") {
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
