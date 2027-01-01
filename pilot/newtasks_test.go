package main

import (
	"encoding/json"
	"go/parser"
	"go/token"
	"strings"
	"testing"
)

func TestPlannerSchedules(t *testing.T) {
	input := []byte(`{"capacity":[4,4],"jobs":[[2,2],[2,1],[1,2]],"edges":[[0,2]]}`)
	for _, schedule := range []string{"[[0,1],[2]]", "[[1,0],[2]]", "[[0],[2,1]]"} {
		if !plannerOK(input, []byte(schedule)) {
			t.Errorf("rejected optimum %s", schedule)
		}
	}
	for _, schedule := range []string{
		"[[0],[1],[2]]", "[[0,2],[1]]", "[[1,2],[0]]", "[[0,1],[2,1]]",
		"[[0],[2]]", "[[0,1],[],[2]]", "[[null,1],[2]]", "[[0,1],[3]]",
		"[[0,1],[-1]]", "[[0,1],[2.0]]", "[[0,1],[true]]", "null", "[]",
	} {
		if plannerOK(input, []byte(schedule)) {
			t.Errorf("accepted %s", schedule)
		}
	}
	for _, c := range load("planner").Cases {
		switch c.Name {
		case "cpu-bound", "memory-bound":
			if plannerOK(c.Input, []byte("[[0,1]]")) {
				t.Error(c.Name)
			}
		case "critical-path":
			if plannerOK(c.Input, []byte("[[0,1],[2],[3],[4]]")) {
				t.Error("accepted a locally greedy schedule")
			}
		}
	}
}

// Independently check the frozen decisions by rescanning the entire prefix.
// No candidate, mutant or reference program runs on the host.
func TestPatchDecisions(t *testing.T) {
	q := load("patch")
	if q.Prompt != read("../tasks/v2/patch/prompt.md") {
		t.Fatal("patch should request only the function")
	}
	for _, suite := range []task{q, holdout(q)} {
		for _, c := range suite.Cases {
			var in struct {
				Limit, Window int
				Requests      []struct{ At, Key, Cost int }
			}
			check(json.Unmarshal(c.Input, &in))
			if in.Limit < 1 || in.Limit > 1000 || in.Window < 1 || in.Window > 1000 || in.Requests == nil || len(in.Requests) > 1000 {
				t.Fatal(c.Name)
			}
			out := []bool{}
			for i, r := range in.Requests {
				if r.At < 0 || r.At > 1000000 || i > 0 && r.At < in.Requests[i-1].At || r.Key < 0 || r.Key > 99 || r.Cost < 1 || r.Cost > 1000 {
					t.Fatalf("%s request %d out of bounds", c.Name, i)
				}
				balance := in.Limit
				for j, p := range in.Requests[:i] {
					if out[j] && p.Key == r.Key && r.At-p.At < in.Window {
						balance -= p.Cost
					}
				}
				out = append(out, balance >= r.Cost)
			}
			if !same(c.Want, encode(out)) {
				t.Errorf("%s expected %v, fixture has %s", c.Name, out, c.Want)
			}
		}
	}
}

func TestPatchBoundary(t *testing.T) {
	const sig = "func admit(limit, window int, requests []Request) []bool"
	const edit = sig + " { return []bool{} }"
	for _, src := range []string{edit, "// ok\n" + edit, strings.Replace(edit, "limit,", "limit int,", 1)} {
		if patchProgram(src) != patchDriver+src {
			t.Errorf("rejected %s", src)
		}
	}
	for _, src := range []string{
		"", sig, "package main\n" + edit, "import \"os\"\n" + edit,
		edit + "\nfunc init() {}", edit + "\nvar extra = 1", edit + "\ntype Alias int",
		"//go:noinline\n" + edit, "/*line bad.go:1*/" + edit, "//line bad.go:1\n" + edit,
		strings.Replace(edit, "admit", "other", 1), strings.Replace(edit, "limit", "n", 1),
		strings.Replace(edit, "admit", "(r Request) admit", 1), strings.Replace(edit, "admit", "admit[T any]", 1),
		strings.Replace(edit, "[]Request", "...Request", 1), strings.Replace(edit, "[]bool", "[1]bool", 1),
		strings.Replace(edit, "[]bool", "(out []bool)", 1), strings.Replace(edit, "[]bool", "([]bool, error)", 1),
		sig + " { _ = _driverOS.Stdout; return nil }", sig + " { main(); return nil }",
		sig + " { println(0); return nil }", edit + strings.Repeat(" ", 256000),
	} {
		if patchProgram(src) != invalidPatch {
			t.Errorf("accepted %.100s", src)
		}
	}
	if _, err := parser.ParseFile(token.NewFileSet(), "main.go", invalidPatch, 0); err == nil {
		t.Fatal("invalid edits must fail to compile")
	}
}

func TestNewTaskControls(t *testing.T) {
	for _, name := range []string{"planner", "patch"} {
		q := load(name)
		primary := map[string]bool{}
		for _, c := range q.Cases {
			primary[c.Name] = true
		}
		for _, c := range holdout(q).Cases {
			if primary[c.Name] || c.Name == "" {
				t.Error(c.Name)
			}
			for _, p := range q.Cases {
				if same(c.Input, p.Input) {
					t.Error("overlapping inputs", c.Name)
				}
			}
		}
		sources := []string{q.Ref}
		for _, m := range q.Mutants {
			if !primary[m.Witness] || m.From == m.To || strings.Count(q.Ref, m.From) != 1 {
				t.Fatal(name, m.Name)
			}
			sources = append(sources, strings.Replace(q.Ref, m.From, m.To, 1))
		}
		for i, src := range sources {
			if name == "patch" {
				src = patchProgram(src)
			}
			if _, err := parser.ParseFile(token.NewFileSet(), "main.go", src, parser.SkipObjectResolution); err != nil {
				t.Errorf("%s control %d: %v", name, i, err)
			}
		}
	}
}

func TestNewTaskWiring(t *testing.T) {
	q := load("patch")
	var job struct{ Answer string }
	for _, tc := range []struct{ src, want string }{
		{"```go\n" + q.Ref + "```", patchDriver + q.Ref},
		{q.Ref + "\nfunc init() {}", invalidPatch},
	} {
		check(json.Unmarshal(jobBytes(q, tc.src, 0, strings.Repeat("0", 32)), &job))
		if job.Answer != tc.want {
			t.Fatal("wrong patch payload")
		}
	}
	p := load("planner")
	c := example{Name: "two", Input: []byte(`{"capacity":[1,1],"jobs":[[1,1],[1,1]],"edges":[]}`), Want: []byte("[[0],[1]]")}
	if caseGrade(p, c, []byte("[[1],[0]]")) != "pass" || caseGrade(p, c, []byte("[[0,1]]")) != "wrong" {
		t.Fatal("planner must grade any optimal schedule")
	}
}
func TestLocalShadowingAllowed(t *testing.T) {
	for _, name := range []string{"main", "print", "println", "_driverOS", "_driverJSON"} {
		src := "func admit(limit,window int,requests []Request) []bool { " + name + ":=make([]bool,len(requests));return " + name + " }"
		if patchProgram(src) != patchDriver+src {
			t.Fatal(name)
		}
	}
}
