package main

import "fmt"

// Freeze the scope separately from additions to the measurement panel.
var positiveTasks = []string{
	"delta", "merge", "ledger", "parser", "envelope",
	"simulation", "lineage", "algorithm", "repair", "packing",
}

func alternateSource(t task) string {
	ext := ".go"
	if t.SQL {
		ext = ".sql"
	}
	return read("../tasks/v2/" + t.Name + "/alternate" + ext)
}

// Each alternative is a standalone submission. As with the reference,
// compilation and execution happen only inside a fresh grading guest.
func positiveControls() bool {
	ok := true
	for i, name := range positiveTasks {
		t := load(name)
		src := alternateSource(t)
		for j, suite := range []task{t, holdout(t)} {
			g := run(suite, src, (2*i+j)%8, "")
			label := []string{"primary", "audit"}[j]
			fmt.Println(string(encode([]any{name, "alternate", label, suite.ID, g})))
			ok = ok && g.Status == "pass" && g.Passed == len(suite.Cases)
		}
	}
	return ok
}
