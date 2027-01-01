// The host owns the oracle. Only input, source and lane cross the guest boundary.
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"reflect"
	"slices"
	"strings"
	"time"
	"unicode/utf8"
)

var panel = []string{"delta", "merge", "ledger", "parser", "envelope", "simulation", "lineage", "algorithm"}

var allTasks = append(slices.Clone(panel), "repair", "packing", "planner", "patch")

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
	Name, Prompt, Ref, ID, Prior string
	SQL                          bool
	Cases                        []example
	Mutants                      []mutation
	Inputs                       []byte
}

func taskPrompt(name string) task {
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
	if name == "planner" || name == "patch" {
		newTaskPrompt(&t)
	}
	return t
}
func load(name string) task {
	d := "../tasks/v2/" + name + "/"
	t := taskPrompt(name)
	check(json.Unmarshal([]byte(read(d+"cases.json")), &t.Cases))
	check(json.Unmarshal([]byte(read(d+"mutations.json")), &t.Mutants))
	if len(t.Cases) == 0 || len(t.Mutants) < 3 {
		panic(name)
	}
	extended(&t)

	seen := map[string]bool{}
	for _, c := range t.Cases {
		if t.Name == "packing" && !packingOK(c.Input, c.Want) {
			panic(c.Name)
		}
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
	t.ID = identity(t).key()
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
	AnswerHash, Exchange, Nonce string
	GuestStart                  float64
	Status                      string
	Passed, Total               int
	Failed                      []string
	Wall, Guest                 float64
	Lane                        int
}

func caseGrade(t task, c example, line []byte) string {
	if !valid(line) {
		return "format"
	}
	if t.Name == "planner" {
		if plannerOK(c.Input, line) {
			return "pass"
		}
		return "wrong"
	}
	if t.Name == "packing" {
		if packingOK(c.Input, line) {
			return "pass"
		}
		return "wrong"
	}
	if t.SQL {
		var problem struct{ Error string }
		if json.Unmarshal(line, &problem) == nil && problem.Error != "" {
			if problem.Error == "steps" {
				return "sql_budget"
			}
			return "query"
		}
	}
	if same(line, c.Want) {
		return "pass"
	}
	return "wrong"
}

func score(t task, out []byte) grade {
	g := grade{Total: len(t.Cases), Status: "format"}
	lines := bytes.Split(bytes.TrimSuffix(out, []byte("\n")), []byte("\n"))
	if len(lines) != g.Total {
		return g
	}
	g.Status = "pass"
	for i, c := range t.Cases {
		status := caseGrade(t, c, lines[i])
		if status == "pass" {
			g.Passed++
			continue
		}
		g.Failed = append(g.Failed, c.Name)
		if g.Status == "pass" || g.Status == "wrong" {
			g.Status = status
		}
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
func jobBytes(t task, src string, lane int, nonce string) []byte {
	b, err := hex.DecodeString(nonce)
	if err != nil || len(b) != 16 {
		panic("invalid job nonce")
	}
	source := clean(src)
	if t.Name == "patch" {
		source = patchProgram(source)
	}
	return encode(map[string]any{"nonce": nonce, "lane": lane, "sql": t.SQL, "answer": source, "inputs": t.Inputs})
}
func reply(t task, wire, b []byte) grade {
	var r struct {
		Request            string
		Code               *int
		Timeout, Truncated *bool
		Start, Seconds     float64
		Stdout, Stderr     []byte
	}
	g := grade{Status: "infra", Total: len(t.Cases)}
	if !validReply(b, &r) || r.Request != digest(wire) || r.Start <= 0 || r.Seconds <= 0 || r.Code == nil || r.Timeout == nil || r.Truncated == nil || r.Stdout == nil || r.Stderr == nil || len(r.Stdout) > 4<<20 || len(r.Stderr) > 4096 || t.SQL && *r.Code != 0 {
		return g
	}
	switch {
	case *r.Timeout: // No trustworthy phase if the outer sandbox deadline fires.
	case !slices.Contains([]int{0, 120, 121, 122}, *r.Code): // Ambiguous or trusted failure, even with partial output.
	case *r.Truncated:
		g.Status = "overflow"
	case *r.Code == 120:
		g.Status = "compile"
	case *r.Code == 121:
		g.Status = "runtime"
	case *r.Code == 122:
		g.Status = "timeout"
	case *r.Code == 0:
		g = score(t, r.Stdout)
	}
	g.GuestStart = r.Start
	g.Guest = r.Seconds
	return g
}
func validReply(b []byte, target any) bool {
	if len(b) > 6<<20 || !utf8.Valid(b) {
		return false
	}
	// Validate exactly one copy of each field. encoding/json alone
	// accepts duplicate and differently cased keys.
	keys := map[string]bool{"request": true, "code": true, "timeout": true, "truncated": true, "start": true, "seconds": true, "stdout": true, "stderr": true}
	scan := json.NewDecoder(bytes.NewReader(b))
	if tok, e := scan.Token(); e != nil || tok != json.Delim('{') {
		return false
	}
	for scan.More() {
		key, e := scan.Token()
		if e != nil || !keys[key.(string)] {
			return false
		}
		delete(keys, key.(string))
		var raw json.RawMessage
		if scan.Decode(&raw) != nil || bytes.Equal(raw, []byte("null")) {
			return false
		}
	}
	if len(keys) != 0 {
		return false
	}
	d := json.NewDecoder(bytes.NewReader(b))
	d.DisallowUnknownFields()
	return d.Decode(target) == nil && d.Decode(new(any)) == io.EOF
}
func verifyGrade(t task, a attempt, base string) string {
	return verifySourceGrade(t, a, base, read(base+".answer"))
}
func verifySourceGrade(t task, a attempt, base, src string) string {
	g := a.Grade
	b, e := os.ReadFile(base + ".guest")
	check(e)
	if digest([]byte(src)) != g.AnswerHash || digest(b) != g.Exchange || g.Lane != a.Lane {
		panic("grade evidence changed")
	}
	if g.Status != "infra" {
		v := reply(t, jobBytes(t, src, a.Lane, g.Nonce), b)
		v.Nonce = g.Nonce
		v.Lane, v.Wall, v.AnswerHash, v.Exchange = g.Lane, g.Wall, g.AnswerHash, g.Exchange
		if !reflect.DeepEqual(g, v) {
			panic("grade replay mismatch")
		}
	}
	return src
}

func run(t task, src string, lane int, private string) grade {
	start := time.Now()
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	cmd := guestCommand(ctx, "./laned grade")
	var id [16]byte
	_, err := rand.Read(id[:])
	check(err)
	nonce := hex.EncodeToString(id[:])
	wire := jobBytes(t, src, lane, nonce)
	cmd.Stdin = bytes.NewReader(wire)
	buf := new(boundedReply)
	cmd.Stdout = buf
	e := cmd.Run()
	b := buf.data
	if buf.cut {
		b = nil
		e = io.ErrShortBuffer
	}
	if private != "" {
		check(os.WriteFile(private+".guest", b, 0600))
	}
	g := grade{Status: "infra", Total: len(t.Cases)}
	if e == nil {
		g = reply(t, wire, b)
	}
	g.Wall = time.Since(start).Seconds()
	g.Nonce = nonce
	g.AnswerHash = digest([]byte(src))
	g.Exchange = digest(b)
	g.Lane = lane
	return g
}
func validate(out io.Writer) bool {
	all := true
	for _, n := range allTasks {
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

// Keep draining oversized SSH replies without allocating unbounded memory.
type boundedReply struct {
	data []byte
	cut  bool
}

func (b *boundedReply) Write(p []byte) (int, error) {
	n := min(len(p), (6<<20)-len(b.data))
	b.data = append(b.data, p[:n]...)
	b.cut = b.cut || n < len(p)
	return len(p), nil
}
