package main

import (
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"time"
)

// The Mac verifies every answer. Only a fixed trusted compile command
// can export an executable. Each invocation gets a clean workspace.
func profile() {
	var p struct {
		Sources []string
		Inputs  [][]byte
	}
	d := json.NewDecoder(io.LimitReader(os.Stdin, 16<<20))
	d.DisallowUnknownFields()
	must(d.Decode(&p))
	require(d.Decode(new(any)) == io.EOF)
	require(len(p.Sources) >= 1 && len(p.Sources) <= 2 && len(p.Inputs) == 3)
	defer lock(7).Close()
	dir, e := os.MkdirTemp("/tmp", "prof-")
	must(e)
	defer os.RemoveAll(dir)
	var paths []string
	for i, src := range p.Sources {
		dst := filepath.Join(dir, strconv.Itoa(i))
		r := execute(7, "compile", []byte(src), nil, dst)
		require(r.Code == 0 && !r.Timeout && !r.Truncated)
		paths = append(paths, dst)
	}
	out := json.NewEncoder(os.Stdout)
	for n, data := range p.Inputs {
		for j := range 7 {
			for k := range paths {
				i := k
				if j%2 == 0 {
					i = len(paths) - k - 1
				}
				start := time.Now()
				r := execute(7, "run", nil, data, paths[i])
				elapsed := time.Since(start).Seconds()
				require(r.Code == 0 && !r.Timeout && !r.Truncated)
				must(out.Encode([]any{n, j, i, elapsed, r.Stdout}))
			}
		}
	}
}
