package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
)

// Keep this outcome separate from the primary grade. Only private answers
// from this campaign are replayed. Never rebuild a missing submission.
func holdout(t task) task {
	t.Cases = append(append(goHoldouts(t.Name), stateHoldouts(t.Name)...), sqlHoldouts(t.Name)...)
	if t.Name == "repair" || t.Name == "packing" {
		check(json.Unmarshal([]byte(read("../tasks/v2/"+t.Name+"/holdout.json")), &t.Cases))
	}
	if t.Name == "algorithm" {
		c := scaled(20000)
		c.Name = "audit-scale-20k"
		t.Cases = append(t.Cases, c)
	}
	if len(t.Cases) == 0 {
		panic(t.Name)
	}
	t.ID = digest(encode([]any{"hold-v2", t.ID, t.Cases}))
	t.Inputs = nil
	for _, c := range t.Cases {
		if t.Name == "packing" && !packingOK(c.Input, c.Want) {
			panic(c.Name)
		}
		if !valid(c.Input) || !valid(c.Want) {
			panic(c.Name)
		}
		v := c.Input
		if t.SQL {
			var s string
			check(json.Unmarshal(v, &s))
			v = encode(read("../tasks/v2/"+t.Name+"/schema.sql") + "\n" + s)
		}
		t.Inputs = append(t.Inputs, append(v, '\n')...)
	}
	return t
}
func audit(roots []string) bool {
	good := true
	for _, name := range allTasks {
		t := load(name)
		h := holdout(t)
		g := run(h, t.Ref, 7, "")
		fmt.Println(string(encode([]any{name, "reference", h.ID, g})))
		if g.Status != "pass" {
			good = false
			continue
		}
		for _, root := range roots {
			if filepath.Base(root) != root || strings.HasPrefix(root, ".") {
				panic("expected private run ID")
			}
			entries, e := os.ReadDir("../.local/v2/" + root)
			check(e)
			for _, entry := range entries {
				if !strings.HasSuffix(entry.Name(), "-"+name+".json") {
					continue
				}
				p := "../.local/v2/" + root + "/" + entry.Name()
				var a attempt
				check(json.Unmarshal([]byte(read(p)), &a))
				if t.ID != a.ID || a.Name != name || !slices.Contains([]int{1, 2, 4}, a.Width) {
					panic("primary mismatch")
				}
				base := strings.TrimSuffix(p, ".json")
				g = grade{Status: "absent", Total: len(h.Cases)}
				if _, e := os.Stat(base + ".answer"); e == nil {
					g = run(h, verifyGrade(t, a, base), 7, "")
				} else if !os.IsNotExist(e) || a.Grade.AnswerHash != "" {
					panic(e)
				}
				fmt.Println(string(encode([]any{name, root + "/" + entry.Name(), h.ID, g})))
				if g.Status == "infra" {
					good = false
				}
			}
		}
	}
	return good
}
