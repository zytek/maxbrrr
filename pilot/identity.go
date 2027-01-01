package main

import (
	"path/filepath"
	"strings"
	"sync"
)

type taskIdentity struct{ Prompt, Fixtures, Comparator, Runtime string }

func (i taskIdentity) key() string { return digest(encode([]any{"typed-v6", i})) }
func hashFiles(paths []string) string {
	var s strings.Builder
	for _, p := range paths {
		s.WriteString(p + " " + digest([]byte(read(p))) + "\n")
	}
	return digest([]byte(s.String()))
}

// Keep the full build (including checks) for provenance. A test-only change
// does not change semantics. Runtime changes invalidate every dependent grade.
var runtimeID = sync.OnceValue(func() string {
	paths := []string{"setup.sh", "worker.go"}
	for _, p := range strings.Fields(read("worker.files")) {
		if !strings.HasSuffix(p, "_test.go") {
			paths = append(paths, p)
		}
	}
	return hashFiles(paths)
})
var buildID = sync.OnceValue(func() string {
	paths := []string{}
	for _, pat := range []string{"*.go", "*.sh", "internal/*/*.go", "cmd/*/*.go", "go.mod", "worker.files"} {
		ps, e := filepath.Glob(pat)
		check(e)
		paths = append(paths, ps...)
	}
	return hashFiles(paths)
})

func identity(t task) taskIdentity {
	files := []string{"grader.go"}
	switch t.Name {
	case "packing":
		files = append(files, "packing.go")
	case "patch":
		files = append(files, "patch.go")
	case "planner":
		files = append(files, "newtasks.go")
	}
	return taskIdentity{digest([]byte(t.Prompt)), digest(encode([]any{t.Cases, t.SQL})), hashFiles(files), runtimeID()}
}
