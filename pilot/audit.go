package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

// Keep this outcome separate from the primary grade. Only private answers
// from this campaign are replayed. Never rebuild a missing submission.
func holdout(t task) task {
	t.Cases = append(append(goHoldouts(t.Name), stateHoldouts(t.Name)...), sqlHoldouts(t.Name)...)
	if t.Name == "planner" || t.Name == "patch" {
		t.Cases = newTaskHoldouts(t.Name)
	}
	if t.Name == "repair" || t.Name == "packing" {
		check(json.Unmarshal([]byte(read("../tasks/v2/"+t.Name+"/holdout.json")), &t.Cases))
	}
	if t.Name == "repair" {
		t.Cases = append(t.Cases, uploadLimit())
	}
	if t.Name == "parser" {
		t.Cases = append(t.Cases, example{"empty-success", encode(map[string]string{"line": " \t \t# 🦊 ignored ' open"}), encode(map[string]any{"words": []any{}})})
	}
	if t.Name == "algorithm" {
		c := scaled(20000)
		c.Name = "audit-scale-20k"
		t.Cases = append(t.Cases, c)
	}
	if len(t.Cases) == 0 {
		panic(t.Name)
	}
	t.ID = digest(encode([]any{"hold-v4", identity(t).Comparator, identity(t).Runtime, t.Name, t.Cases}))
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
func audit(ctx context.Context, w io.Writer, roots []string) bool {

	dir, e := os.MkdirTemp("../.local/v2", "hold-")
	check(e)
	index := 0
	next := func() string { return filepath.Join(dir, fmt.Sprint(index)) }
	record := func(name, source, id string, g grade) {
		_, e := fmt.Fprintln(w, string(encode([]any{name, source, id, g, filepath.Base(dir)})))
		check(e)
		index++
	}
	for _, name := range allTasks {
		t := load(name)
		h := holdout(t)
		if _, ok := cutoff(ctx, time.Now(), time.Second); !ok {
			return false
		}
		g := run(h, t.Ref, 7, next())
		record(name, "reference", h.ID, g)
		if g.Status != "pass" {
			return false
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
					if _, ok := cutoff(ctx, time.Now(), time.Second); !ok {
						return false
					}
					g = run(h, verifyGrade(t, a, base), 7, next())
				} else if !os.IsNotExist(e) || a.Grade.AnswerHash != "" {
					panic(e)
				}
				record(name, root+"/"+entry.Name(), h.ID, g)
				if g.Status == "infra" {
					return false
				}
			}
		}
	}
	return true
}

// A conflict at the last byte must not write the preceding 255 missing bytes.
func uploadLimit() example {
	type chunk struct {
		At   int   `json:"at"`
		Data []int `json:"data"`
	}
	type receipt struct {
		OK   bool `json:"ok"`
		Next int  `json:"next"`
	}
	data := make([]int, 256)
	for i := range data {
		data[i] = i
	}
	bad := slices.Clone(data)
	bad[255] = 0
	chunks := []chunk{{255, []int{255}}, {0, bad}, {0, data}}
	receipts := []receipt{{true, 0}, {false, 0}, {true, 256}}
	for len(chunks) < 499 {
		chunks = append(chunks, chunk{0, data})
		receipts = append(receipts, receipt{true, 256})
	}
	chunks = append(chunks, chunk{256, []int{}})
	receipts = append(receipts, receipt{true, 256})
	return example{"max-upload", encode(map[string]any{"size": 256, "chunks": chunks}), encode(map[string]any{"receipts": receipts, "bytes": data})}
}
