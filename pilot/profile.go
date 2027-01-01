package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// Optional diagnostic. Times include a clean sandbox, process start and
// JSON I/O. Results are provisional until *every* timed output validates.
func profile(target string) {
	t := load("algorithm")
	sources := []string{t.Ref}
	if target != "" {
		if !strings.HasSuffix(target, "-algorithm.json") || filepath.Clean(target) != target || strings.Count(target, "/") != 1 || strings.HasPrefix(target, ".") || filepath.IsAbs(target) {
			panic("expected RUN_ID/SEED-cWIDTH-algorithm.json")
		}
		path := "../.local/v2/" + target
		var a attempt
		check(json.Unmarshal([]byte(read(path)), &a))
		if a.ID != t.ID || a.Grade.Status != "pass" {
			panic("requires primary pass")
		}
		sources = append(sources, clean(read(strings.TrimSuffix(path, ".json")+".answer")))
	}
	sizes := []int{2000, 20000, 80000}
	inputs := [][]byte{}
	cases := []example{}
	for _, n := range sizes {
		c := scaled(n)
		cases = append(cases, c)
		inputs = append(inputs, append(c.Input, '\n'))
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, "ssh", "-F", filepath.Join(os.Getenv("HOME"), ".lima/maxbrrr/ssh.config"), "-S", os.Getenv("PILOT_SOCKET"), "-o", "ForwardAgent=no", "-l", "benchmark", "lima-maxbrrr", "cd pilot02 && python3 -IS pilot/profile.py")
	cmd.Env = []string{"PATH=/usr/bin:/bin"}
	cmd.Stdin = bytes.NewReader(encode(map[string]any{"sources": sources, "inputs": inputs}))
	out, e := cmd.Output()
	check(e)
	seen := map[[3]int]bool{}
	var rows [][]any
	s := bufio.NewScanner(bytes.NewReader(out))
	for s.Scan() {
		var r []json.RawMessage
		check(json.Unmarshal(s.Bytes(), &r))
		var k [3]int
		var elapsed float64
		var output []byte
		for i := range k {
			check(json.Unmarshal(r[i], &k[i]))
		}
		check(json.Unmarshal(r[3], &elapsed))
		check(json.Unmarshal(r[4], &output))
		if k[0] < 0 || k[0] >= len(sizes) || k[1] < 0 || k[1] > 6 || k[2] < 0 || k[2] >= len(sources) || seen[k] || elapsed <= 0 || !same(output, cases[k[0]].Want) {
			panic("invalid profile")
		}
		seen[k] = true
		rows = append(rows, []any{sizes[k[0]], k[1], k[2], elapsed})
	}
	check(s.Err())
	if len(rows) != len(sources)*len(sizes)*7 {
		panic("incomplete profile")
	}
	fmt.Println(string(encode(rows)))
}
