package main

import "testing"

func TestExternalOutcomes(t *testing.T) {
	pass := externalGrade{Status: "pass"}
	fail := externalGrade{Status: "wrong"}
	ok := externalPair{pass, pass}
	missed := externalPair{fail, pass}
	falsePositive := externalPair{pass, fail}
	var s externalTrial
	for _, row := range []externalRow{
		{First: ok},
		{First: falsePositive},
		{First: missed, Revision: &ok},
		{First: missed, Revision: &falsePositive},
		{First: missed},
	} {
		s.add(row)
	}
	if s.Planned != 5 || s.First != 2 || s.Audited != 1 || s.Eligible != 3 || s.Revised != 2 || s.Recovered != 1 || s.EventualAudited != 2 {
		t.Fatalf("bad denominators: %+v", s)
	}
	defer func() {
		if recover() == nil {
			t.Fatal("accepted a revision after a primary pass")
		}
	}()
	s.add(externalRow{First: falsePositive, Revision: &ok})
}
