package main

import (
	"encoding/json"
	"go/ast"
	"go/parser"
	"go/token"
	"strings"
)

func newTaskPrompt(t *task) {
	if t.Name == "planner" {
		checkPlannerCases(t.Cases)
	}
	if t.Name == "patch" {
		// The driver, including all JSON framing, is host-owned.
		t.Prompt = read("../tasks/v2/patch/prompt.md")
	}
}

func newTaskHoldouts(name string) []example {
	if name != "planner" && name != "patch" {
		return nil
	}
	var cases []example
	check(json.Unmarshal([]byte(read("../tasks/v2/"+name+"/holdout.json")), &cases))
	if name == "planner" {
		checkPlannerCases(cases)
	}
	return cases
}

func checkPlannerCases(cases []example) {
	for _, c := range cases {
		if !plannerOK(c.Input, c.Want) {
			panic("invalid planner fixture " + c.Name)
		}
	}
}

// Check the submitted schedule directly before computing its optimality.
// A pointer distinguishes a JSON null from job zero.
func plannerOK(input, output []byte) bool {
	var s struct {
		Capacity    []int
		Jobs, Edges [][]int
	}
	var rounds [][]*int
	if json.Unmarshal(input, &s) != nil || len(s.Capacity) != 2 || s.Jobs == nil || len(s.Jobs) > 10 || s.Edges == nil {
		return false
	}
	n := len(s.Jobs)
	if json.Unmarshal(output, &rounds) != nil || rounds == nil || len(rounds) > n {
		return false
	}
	for _, c := range s.Capacity {
		if c < 1 || c > 100 {
			return false
		}
	}
	for _, job := range s.Jobs {
		if len(job) != 2 || job[0] < 1 || job[1] < 1 || job[0] > s.Capacity[0] || job[1] > s.Capacity[1] {
			return false
		}
	}
	when := make([]int, n)
	for i, round := range rounds {
		if len(round) == 0 {
			return false
		}
		var used [2]int
		for _, p := range round {
			if p == nil || *p < 0 || *p >= n || when[*p] != 0 {
				return false
			}
			when[*p] = i + 1
			for r, v := range s.Jobs[*p] {
				used[r] += v
				if used[r] > s.Capacity[r] {
					return false
				}
			}
		}
	}
	for _, r := range when {
		if r == 0 {
			return false
		}
	}
	needs := make([]int, n)
	for _, edge := range s.Edges {
		if len(edge) != 2 || edge[0] < 0 || edge[0] >= n || edge[1] < 0 || edge[1] >= n {
			return false
		}
		a, b := edge[0], edge[1]
		if when[a] >= when[b] || needs[b]&(1<<a) != 0 {
			return false
		}
		needs[b] |= 1 << a
	}

	// Every possible next round is a nonempty subset of currently ready
	// jobs that fits both budgets. Each transition adds bits, so numeric
	// order is topological. At most 3^10 transitions, independent of the
	// reference's search over assignments of individual jobs to slots.
	full := (1 << n) - 1
	fits := make([]bool, full+1)
	cost := make([]int, full+1)
	for mask := 1; mask <= full; mask++ {
		cpu, mem := 0, 0
		for j, job := range s.Jobs {
			if mask&(1<<j) != 0 {
				cpu += job[0]
				mem += job[1]
			}
		}
		fits[mask] = cpu <= s.Capacity[0] && mem <= s.Capacity[1]
		cost[mask] = n + 1
	}
	for done := 0; done < full; done++ {
		if cost[done] == n+1 {
			continue
		}
		ready := 0
		for j, deps := range needs {
			if done&(1<<j) == 0 && deps&^done == 0 {
				ready |= 1 << j
			}
		}
		for next := ready; next != 0; next = (next - 1) & ready {
			if fits[next] {
				cost[done|next] = min(cost[done|next], cost[done]+1)
			}
		}
	}
	return len(rounds) == cost[full]
}

const patchDriver = `package main
import (
	_driverJSON "encoding/json"
	_driverOS "os"
)
type Request struct { At, Key, Cost int }

func main() {
	dec := _driverJSON.NewDecoder(_driverOS.Stdin)
	enc := _driverJSON.NewEncoder(_driverOS.Stdout)
	for {
		var q struct {
			Limit, Window int
			Requests []Request
		}
		if dec.Decode(&q) != nil { return }
		if enc.Encode(admit(q.Limit, q.Window, q.Requests)) != nil { return }
	}
}
`

func patchType(expr ast.Expr, name string) bool {
	if strings.HasPrefix(name, "[]") {
		s, ok := expr.(*ast.ArrayType)
		if !ok || s.Len != nil {
			return false
		}
		expr, name = s.Elt, name[2:]
	}
	id, ok := expr.(*ast.Ident)
	return ok && id.Name == name
}

// Accept grouped or separate int parameters. A function's exact name,
// parameter names and types, and sole unnamed result are part of the edit.
func patchSignature(f *ast.FuncDecl) bool {
	if f.Name.Name != "admit" || f.Recv != nil || f.Body == nil || f.Type.TypeParams != nil {
		return false
	}
	names := []string{"limit", "window", "requests"}
	types := []string{"int", "int", "[]Request"}
	i := 0
	for _, p := range f.Type.Params.List {
		if len(p.Names) == 0 {
			return false
		}
		for _, id := range p.Names {
			if i >= len(names) || id.Name != names[i] || !patchType(p.Type, types[i]) {
				return false
			}
			i++
		}
	}
	result := f.Type.Results
	return i == len(names) && result != nil && len(result.List) == 1 &&
		len(result.List[0].Names) == 0 && patchType(result.List[0].Type, "[]bool")
}

const invalidPatch = "package main\nfunc main() { @ }\n"

// Parsing is an edit boundary only. Even valid replacements remain untrusted
// and are compiled and executed only by the isolated guest.
func patchProgram(src string) string {
	if len(src)+len(patchDriver) > 256000 {
		return invalidPatch
	}
	file, err := parser.ParseFile(token.NewFileSet(), "replacement.go", "package main\n"+src, parser.SkipObjectResolution|parser.ParseComments)
	if err != nil || len(file.Decls) != 1 {
		return invalidPatch
	}
	f, ok := file.Decls[0].(*ast.FuncDecl)
	if !ok || !patchSignature(f) {
		return invalidPatch
	}
	for _, group := range file.Comments {
		for _, c := range group.List {
			if strings.HasPrefix(c.Text, "//go:") || strings.HasPrefix(c.Text, "//line ") || strings.HasPrefix(c.Text, "/*line ") {
				return invalidPatch
			}
		}
	}
	ast.Inspect(f.Body, func(n ast.Node) bool {
		if id, isID := n.(*ast.Ident); isID {
			switch id.Name {
			case "_driverOS", "_driverJSON", "main", "print", "println":
				ok = false
			}
		}
		return ok
	})
	if !ok {
		return invalidPatch
	}
	return patchDriver + src
}
