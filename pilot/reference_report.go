package main

import (
	"encoding/json"
	"fmt"
	"os"
	"strings"
)

// Only expose labels reconstructed from the fixture and verified exchange.
// Caller-supplied paths, model identities and session IDs stay private.
type externalGrade struct {
	Digest, Status string
	Passed, Checks int
	Failed         []string `json:",omitempty"`
}
type externalPair struct{ Primary, Audit externalGrade }
type externalRow struct {
	Task     string
	First    externalPair
	Revision *externalPair `json:",omitempty"`
}
type externalTrial struct {
	Trial, Planned, First, Audited, Eligible, Revised, Recovered, EventualAudited int
	Rows                                                                          []externalRow
}

func (p externalPair) passes() bool { return p.Primary.Status == "pass" && p.Audit.Status == "pass" }
func (s *externalTrial) add(row externalRow) {
	s.Planned++
	if row.First.Primary.Status == "pass" {
		s.First++
		if row.First.passes() {
			s.Audited++
			s.EventualAudited++
		}
		if row.Revision != nil {
			panic("revision after success")
		}
	} else {
		s.Eligible++
		if row.Revision != nil {
			s.Revised++
			if row.Revision.passes() {
				s.Recovered++
				s.EventualAudited++
			}
		}
	}
	s.Rows = append(s.Rows, row)
}
func savedPair(root string, t task) externalPair {
	base := root + "/evidence/" + t.Name
	src := read(base + ".answer")
	if src != read(root+"/"+t.Name+".answer") {
		panic("submission mismatch")
	}
	extract := func(q task, i string) externalGrade {
		var g grade
		check(json.Unmarshal([]byte(read(base+i+".grade")), &g))
		if g.Status == "infra" {
			panic("incomplete external grade")
		}
		verifySourceGrade(q, attempt{Lane: 0, Grade: g}, base+i, src)
		return externalGrade{q.ID, g.Status, g.Passed, g.Total, g.Failed}
	}
	return externalPair{extract(t, ".0"), extract(holdout(t), ".1")}
}
func externalReport(ids []string) []externalTrial {
	if len(ids) < 1 || len(ids) > 5 {
		usageError()
	}
	var trials []externalTrial
	for i, id := range ids {
		if strings.HasSuffix(id, "-rev") {
			panic("expected original packet")
		}
		root := controlDir(id)
		rev := root + "-rev"
		haveRevision := true
		if _, e := os.Stat(rev + "/evidence"); os.IsNotExist(e) {
			haveRevision = false
		} else {
			check(e)
		}
		var packet strings.Builder
		s := externalTrial{Trial: i + 1}
		for j := range allTasks {
			t := load(allTasks[(j+3*i)%len(allTasks)])
			fmt.Fprintf(&packet, "\n## %s.answer\n\n%s\n", t.Name, t.Prompt)
			row := externalRow{Task: t.Name, First: savedPair(root, t)}
			if haveRevision && row.First.Primary.Status != "pass" {
				p := savedPair(rev, t)
				row.Revision = &p
			}
			s.add(row)
		}
		if read(root+"/questions.md") != packet.String() {
			panic("original prompt or rotation mismatch")
		}
		if haveRevision {
			verifyFollowup(root, rev, s.Eligible)
		}
		trials = append(trials, s)
	}
	return trials
}

// Older packets used a different task order. Verify the complete set of
// exchanges without demanding a specific order for the revision packet.
func verifyFollowup(root, rev string, eligible int) {
	text := read(rev + "/questions.md")
	n := 0
	for _, name := range allTasks {
		if _, e := os.Stat(rev + "/evidence/" + name + ".answer"); os.IsNotExist(e) {
			continue
		} else {
			check(e)
		}
		t := load(name)
		want := fmt.Sprintf("\n## %s.answer\n\nUser\n%s\n\nAssistant\n%s\n\nUser\n%s\n", name, t.Prompt, read(root+"/evidence/"+name+".answer"), revisionPrompt)
		if !strings.Contains(text, want) {
			panic("follow-up mismatch for " + name)
		}
		text = strings.Replace(text, want, "", 1)
		n++
	}
	if n != eligible || strings.TrimSpace(text) != "" {
		panic("follow-up coverage mismatch")
	}
}
