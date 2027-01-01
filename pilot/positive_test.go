package main

import (
	"bytes"
	"encoding/json"
	"go/parser"
	"go/token"
	"strings"
	"testing"
)

func TestParserZeroErrors(t *testing.T) {
	base := load("parser")
	audit := holdout(base)
	for _, probe := range []struct {
		suite      task
		line, kind string
	}{
		{base, "\\", "escape"},
		{base, "'", "quote"},
		{audit, "'猫\\", "quote"},
		{audit, "\"a\\\"", "quote"},
	} {
		found := false
		for _, c := range probe.suite.Cases {
			if !same(c.Input, encode(map[string]string{"line": probe.line})) {
				continue
			}
			found = true
			if probe.kind == "escape" && c.Name != "escape-at-zero" {
				t.Fatal("mutation witness renamed")
			}
			if !same(c.Want, encode(map[string]any{"error": probe.kind, "at": 0})) ||
				caseGrade(probe.suite, c, encode(map[string]string{"error": probe.kind})) != "wrong" {
				t.Fatalf("%s must require an explicit zero", c.Name)
			}
		}
		if !found {
			t.Fatalf("missing zero error for %q", probe.line)
		}
	}
	for _, m := range base.Mutants {
		if m.Name != "omit-zero-error-offset" {
			continue
		}
		if m.Witness != "escape-at-zero" || strings.Count(base.Ref, m.From) != 1 {
			t.Fatal("broken zero-offset mutation")
		}
		src := strings.Replace(base.Ref, m.From, m.To, 1)
		if _, err := parser.ParseFile(token.NewFileSet(), "mutant.go", src, 0); err != nil {
			t.Fatal(err)
		}
		return
	}
	t.Fatal("missing zero-offset mutation")
}

func TestSimulationBundles(t *testing.T) {
	base := load("simulation")
	for _, suite := range []task{base, holdout(base)} {
		lines := bytes.Split(bytes.TrimSuffix(suite.Inputs, []byte("\n")), []byte("\n"))
		if len(lines) != len(suite.Cases) || len(lines) > 32 || len(suite.Inputs) > 5<<20 {
			t.Fatal("simulation input bundle exceeds contract")
		}
		events, output := 0, 0
		for i, c := range suite.Cases {
			var q struct {
				TTL    int
				Events []struct {
					At, Token    int
					ID, Team, Op string
				}
			}
			var want []any
			check(json.Unmarshal(lines[i], &q))
			check(json.Unmarshal(c.Want, &want))
			if len(lines[i])+1 > 1<<20 || q.TTL < 1 || q.TTL > 1000 || q.Events == nil ||
				len(q.Events) > 2000 || want == nil || len(q.Events) != len(want) {
				t.Fatal(c.Name)
			}
			last := 0
			for j, e := range q.Events {
				if e.At < last || e.At > 1000000 || e.Token < -10000 || e.Token > 10000 {
					t.Fatal(c.Name, j)
				}
				last = e.At
				switch e.Op {
				case "push":
					if len(e.ID) < 1 || len(e.ID) > 32 || len(e.Team) < 1 || len(e.Team) > 32 {
						t.Fatal(c.Name, j)
					}
				case "take", "retry", "finish":
				default:
					t.Fatal(c.Name, j)
				}
			}
			events += len(q.Events)
			size := len(encode(want)) + 1
			if size > 512<<10 {
				t.Fatal(c.Name, size)
			}
			output += size
		}
		if events > 10000 || output > 3<<20 {
			t.Fatal(events, output)
		}
		t.Logf("%d records, %d events, %d input bytes, %d compact output bytes", len(lines), events, len(suite.Inputs), output)
	}
}

func TestSimulationEscapingBudget(t *testing.T) {
	// Charge every input event as a maximal push, every result as a
	// successful take, and every record for its wrapper and newline.
	id := strings.Repeat("\x00", 32) // six encoded bytes per decoded byte
	push := len(encode(map[string]any{"op": "push", "at": 1000000, "id": id, "team": id})) + 1
	take := len(encode(map[string]any{"id": id, "token": 2000})) + 1
	wrapper := len("{\"ttl\":1000,\"events\":[]}\n")
	if wrapper+2000*push > 1<<20 || 32*wrapper+10000*push > 5<<20 ||
		3+2000*take > 512<<10 || 32*3+10000*take > 3<<20 {
		t.Fatal("escaped records exceed simulation contract")
	}
	// The controller base64-encodes input and JSON-escapes the answer. Include
	// worst-case source escaping and the full nonce-bearing job envelope.
	wire := jobBytes(task{Name: "simulation", Inputs: make([]byte, 5<<20)}, strings.Repeat("\x00", 256000), 7, strings.Repeat("a", 32))
	if len(wire) > 10_000_000 {
		t.Fatal(len(wire))
	}
}
