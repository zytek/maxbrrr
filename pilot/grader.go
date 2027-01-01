// The host owns the oracle. Only input, source and lane cross the guest boundary.
package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"time"
	"unicode/utf8"
)

var panel = []string{"delta", "merge", "ledger", "parser", "envelope", "simulation", "lineage", "algorithm"}

func check(e error) {
	if e != nil {
		panic(e)
	}
}
func read(p string) string   { b, e := os.ReadFile(p); check(e); return string(b) }
func encode(x any) []byte    { b, e := json.Marshal(x); check(e); return b }
func digest(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }

type example struct {
	Name        string
	Input, Want json.RawMessage
}
type mutation struct{ Name, From, To, Witness string }
type task struct {
	Name, Prompt, Ref, ID string
	SQL                   bool
	Cases                 []example
	Mutants               []mutation
	Inputs                []byte
}

func load(name string) task {
	d := "../tasks/v2/" + name + "/"
	t := task{Name: name}
	prompt := read(d + "prompt.md")
	if _, e := os.Stat(d + "schema.sql"); e == nil {
		t.SQL = true
		t.Ref = read(d + "reference.sql")
		schema := read(d + "schema.sql")
		t.Prompt = prompt + "\nSchema:\n" + schema + "\nReturn only a single read-only SQLite 3.46 SELECT query (WITH allowed). No markdown. Each test has a fresh database. Use integer results. Queries have a 2 million VM instruction budget per test."
	} else {
		t.Ref = read(d + "reference.go")
		t.Prompt = prompt + "\nReturn only one complete Go 1.26 standard-library main program. No markdown. Read newline-delimited JSON from stdin until EOF. Write exactly one compact JSON value per input line, in order. Integers only for numbers. No extra output. Independent requests. Maximum record size 4 MiB."
	}
	check(json.Unmarshal([]byte(read(d+"cases.json")), &t.Cases))
	check(json.Unmarshal([]byte(read(d+"mutations.json")), &t.Mutants))
	if len(t.Cases) == 0 || len(t.Mutants) < 3 {
		panic(name)
	}
	extended(&t)
	seen := map[string]bool{}
	for _, c := range t.Cases {
		if seen[c.Name] || c.Name == "" || !valid(c.Want) || !valid(c.Input) {
			panic("bad case " + c.Name)
		}
		seen[c.Name] = true
		var input any
		check(json.Unmarshal(c.Input, &input))
		if t.SQL {
			input = read(d+"schema.sql") + "\n" + input.(string)
		}
		t.Inputs = append(t.Inputs, append(encode(input), '\n')...)
	}
	t.ID = digest(encode([]any{"typed-v2", t.Prompt, t.Cases, t.Ref, t.Mutants, read("grader.go"), read("guest.py"), read("query.py"), read("../src/maxbrrr/sandbox.py"), read("setup.sh")}))
	return t
}

// Disallow duplicate keys, coercion of booleans, trailing documents and invalid UTF-8.
func valid(b []byte) bool {
	if !utf8.Valid(b) || !json.Valid(b) {
		return false
	}
	dec := json.NewDecoder(bytes.NewReader(b))
	dec.UseNumber()
	var parse func(int) bool
	parse = func(depth int) bool {
		if depth > 64 {
			return false
		}
		tok, e := dec.Token()
		if e != nil {
			return false
		}
		switch tok {
		case json.Delim('{'), json.Delim('['):
			seen := map[string]bool{}
			for dec.More() {
				if tok == json.Delim('{') {
					key, e := dec.Token()
					if e != nil || seen[key.(string)] {
						return false
					}
					seen[key.(string)] = true
				}
				if !parse(depth + 1) {
					return false
				}
			}
			_, e = dec.Token()
			return e == nil
		}
		if n, ok := tok.(json.Number); ok {
			v, e := n.Int64()
			return e == nil && v >= -9007199254740991 && v <= 9007199254740991
		}
		return true
	}
	return parse(0)
}
func same(a, b []byte) bool {
	var x, y any
	return valid(a) && valid(b) && json.Unmarshal(a, &x) == nil && json.Unmarshal(b, &y) == nil && reflect.DeepEqual(x, y)
}

type grade struct {
	Status        string
	Passed, Total int
	Failed        []string
	Wall, Guest   float64
	Lane          int
}

func score(t task, out []byte) grade {
	g := grade{Total: len(t.Cases), Status: "format"}
	lines := bytes.Split(bytes.TrimSpace(out), []byte("\n"))
	if len(lines) != g.Total {
		return g
	}
	for i, c := range t.Cases {
		if !valid(lines[i]) {
			return g
		}
		var problem struct{ Error string }
		if t.SQL && json.Unmarshal(lines[i], &problem) == nil && problem.Error != "" {
			g.Status = "query"
			if problem.Error == "steps" {
				g.Status = "sql_budget"
			}
			return g
		}
		if same(lines[i], c.Want) {
			g.Passed++
		} else {
			g.Failed = append(g.Failed, c.Name)
		}
	}
	g.Status = "pass"
	if g.Passed != g.Total {
		g.Status = "wrong"
	}
	return g
}
func clean(s string) string {
	s = strings.TrimSpace(s)
	if strings.HasPrefix(s, "\x60\x60\x60") && strings.HasSuffix(s, "\n\x60\x60\x60") {
		head, body, _ := strings.Cut(s, "\n")
		switch strings.TrimSpace(head[3:]) {
		case "", "go", "golang", "sql", "sqlite":
			return strings.TrimSuffix(body, "\x60\x60\x60")
		}
	}
	return s
}
func run(t task, src string, lane int, private string) grade {
	start := time.Now()
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "ssh", "-F", filepath.Join(os.Getenv("HOME"), ".lima/maxbrrr/ssh.config"), "-o", "ControlPath="+os.Getenv("PILOT_SOCKET"), "-o", "ControlMaster=no", "-o", "ConnectTimeout=5", "-o", "ForwardAgent=no", "-o", "BatchMode=yes", "-l", "benchmark", "lima-maxbrrr", "cd pilot02 && python3 -IS pilot/guest.py")
	cmd.Stdin = bytes.NewReader(encode(map[string]any{"lane": lane, "sql": t.SQL, "answer": clean(src), "inputs": t.Inputs}))
	cmd.Env = []string{"PATH=/usr/bin:/bin"}
	b, e := cmd.Output()
	var r struct {
		Code               int
		Timeout, Truncated bool
		Seconds            float64
		Stdout, Stderr     []byte
	}
	g := grade{Status: "infra", Total: len(t.Cases)}
	if private != "" {
		check(os.WriteFile(private+".guest", b, 0600))
	}
	if e == nil && json.Unmarshal(b, &r) == nil && r.Seconds > 0 {
		switch {
		case r.Timeout:
			g.Status = "timeout"
		case r.Truncated:
			g.Status = "overflow"
		case r.Code == 125:
		case r.Code == 120:
			g.Status = "compile"
		case r.Code == 121:
			g.Status = "runtime"
		case r.Code == 0:
			g = score(t, r.Stdout)
		}
	}
	g.Wall = time.Since(start).Seconds()
	g.Guest = r.Seconds
	g.Lane = lane
	return g
}
func validate(out io.Writer) bool {
	all := true
	for _, n := range panel {
		t := load(n)
		for i := 0; i <= len(t.Mutants); i++ {
			src, label, want := t.Ref, "reference", "pass"
			if i > 0 {
				m := t.Mutants[i-1]
				if strings.Count(src, m.From) != 1 {
					panic(m.Name)
				}
				src = strings.Replace(src, m.From, m.To, 1)
				label = m.Name
				want = "wrong"
			}
			g := run(t, src, i%8, "")
			if g.Status != want || (i > 0 && !slices.Contains(g.Failed, t.Mutants[i-1].Witness)) {
				all = false
			}
			fmt.Fprintln(out, string(encode([]any{n, label, t.ID, g})))
		}
	}
	return all
}
