package main

import (
	"context"
	"fmt"
	"maxbrrr/pilot/internal/probes"
	"os"
	"strings"
)

type inventory struct {
	Planned, Admitted, Terminal, Missing, Unresolved, NotAdmitted int
	Stage                                                         string
	Verified                                                      *publicReport `json:",omitempty"`
}

func reviewRun(id string) any {
	root := stageRoot(id)
	if _, err := os.Stat(root); err != nil {
		panic("unknown run")
	}
	if strings.HasSuffix(id, "-retry429") || strings.HasSuffix(id, "-retrymissing") {
		var parent string
		readRecord(root+"parent", &parent)
		return retryCampaign(context.Background(), parent, id, false)
	}
	if strings.HasSuffix(id, "-pair") {
		return pairReport(id)
	}
	if strings.HasSuffix(id, "-campaign") {
		return campaignProgress(id)
	}
	if exists(root + "owner") {
		var owner string
		readRecord(root+"owner", &owner)
		return campaignProgress(owner)
	}
	return reviewStage(id)
}
func reviewStage(id string) any {
	root := stageRoot(id)
	if exists(root + "campaign") {
		return campaignReport(id)
	}
	if strings.HasSuffix(id, "-probes") {
		if exists(root + "summary") {
			return checkedProbes(root)
		}
		v := inventory{Stage: "probes"}
		for _, p := range probes.Plans() {
			v.Planned++
			base := fmt.Sprintf("%s%d-%s", root, p.Seed, p.Kind)
			if exists(base + ".request") {
				v.Admitted++
			}
			if exists(base + ".result") {
				v.Terminal++
			}
		}
		v.Missing = v.Planned - v.Terminal
		v.NotAdmitted = v.Planned - v.Admitted
		return v
	}
	if exists(root + "summary") {
		v, _ := checkedStage(id)
		return v
	}
	if strings.HasSuffix(id, "-static") || strings.HasSuffix(id, "-fresh") {
		return recoveryReport(id, "")
	}
	return interrupted(root, schedule(seriesMode(id)))
}

// An inventory never confers pass credit on a historical or partial stage.
func interrupted(root string, d design) inventory {
	v := inventory{Stage: "direct"}
	current := true
	for i, order := range d.Orders {
		for _, w := range order {
			for _, name := range d.Names {
				v.Planned++
				base := fmt.Sprintf("%s%d-c%d-%s", root, d.First+i, w, name)
				sent := exists(base + ".request")
				if sent {
					v.Admitted++
				}
				if !exists(base + ".json") {
					continue
				}
				var a attempt
				readRecord(base+".json", &a)
				if a.Name != name || a.Width != w || a.Seed != d.First+i || a.Effort != d.Effort || a.Limit != d.Limit || !knownStatus(a.Grade.Status) || !sent || digest([]byte(read(base+".request"))) != a.Request {
					panic("unbound record")
				}
				if a.Version != protocol {
					current = false
				}
				v.Terminal++
				if unresolved(publicRow{Outcome: a.Grade.Status}) {
					v.Unresolved++
				}
			}
		}
	}
	v.Missing = v.Planned - v.Terminal
	v.NotAdmitted = v.Planned - v.Admitted
	if current && v.Terminal > 0 {
		id := strings.TrimPrefix(strings.TrimSuffix(root, "/"), "../.local/v2/")
		r := report(id, "")
		v.Verified = &r
	}
	return v
}
