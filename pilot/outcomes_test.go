package main

import "testing"

func TestPolicyAccounting(t *testing.T) {
	b := publicBlock{Width: 1, Seed: 301, Planned: 7, Complete: true, Seconds: 70}
	for i, s := range []string{"pass", "length", "transport", "wrong", "compile", "wrong", "runtime"} {
		r := publicRow{Task: string(rune('a' + i)), SourceFormat: "bare", Outcome: s, AuditDigest: "test", Audit: "pass"}
		if i == 1 || i == 2 {
			r.SourceFormat = "absent"
		}
		b.Attempts = append(b.Attempts, r)
	}
	c := publicBlock{Width: 1, Seed: 1301, Planned: 4, Seconds: 14, Attempts: []publicRow{
		{Task: "d", Outcome: "pass", AuditDigest: "test", Audit: "wrong"}, {Task: "e", Outcome: "wrong"}, {Task: "f", Outcome: "infra"}}}
	p := publicReport{Protocol: protocol, Blocks: []publicBlock{b}}
	q := publicReport{Protocol: revisionVersion + "static", Blocks: []publicBlock{c}}
	d := joined(p, q, 1, 1)
	if d.Eventual != 2 || d.EventualAudited != 1 || d.AuditLoss != 1 || d.Eligible != 4 || d.Attempted != 3 || d.Missing != 1 || d.RepairUnresolved != 1 || d.StillFailed != 1 || d.NoSource != 1 || d.MissingCost != 10 || d.FirstSeconds+d.AddedSeconds != 84 {
		t.Fatal(d)
	}
	defer func() {
		if recover() == nil {
			t.Fatal("duplicate revision")
		}
	}()
	q.Blocks[0].Attempts = append(c.Attempts, c.Attempts[0])
	joined(p, q, 1, 1)
}
