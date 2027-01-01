package main

import (
	"bytes"
	"testing"
)

func TestClassification(t *testing.T) {
	syntax := diagnostic{buf: []byte("# command-line-arguments\n./main.go:3:2: syntax error")}
	for _, test := range []struct {
		name    string
		stage   phase
		exit    int
		expired bool
		d       diagnostic
		want    int
	}{
		{"cache-timeout", cache, -1, true, diagnostic{}, infra},
		{"cache-failed", cache, 1, false, syntax, infra},
		{"build-timeout", build, -1, true, diagnostic{}, deadline},
		{"source", build, 1, false, syntax, compileFailure},
		{"failed-toolchain", build, 2, false, syntax, infra},
		{"unknown-diagnostic", build, 1, false, diagnostic{}, infra},
		{"truncated", build, 1, false, diagnostic{syntax.buf, true}, infra},
		{"build-signal", build, -1, false, syntax, infra},
		{"success", solve, 0, false, diagnostic{}, 0},
		{"candidate-timeout", solve, -1, true, diagnostic{}, deadline},
		{"candidate-signal", solve, -1, false, diagnostic{}, infra},
		{"status-collision", solve, 125, false, syntax, runFailure},
	} {
		t.Run(test.name, func(t *testing.T) {
			if got := status(test.stage, test.exit, test.expired, test.d); got != test.want {
				t.Fatalf("got %d, want %d", got, test.want)
			}
		})
	}
}

func TestCompilerEvidence(t *testing.T) {
	for text, want := range map[string]bool{
		"main.go:1:1: expected 'package'":                                                      true,
		"/work/main.go:2:8: package xyz is not in std":                                         true,
		"-buildmode=exe requires exactly one main package\n":                                   true,
		"runtime.main_main·f: function main is undeclared in the main package":                 true,
		"./main.go:3:2: syntax error\ncompile: signal: killed":                                 false,
		"main.go:2:3: internal compiler error":                                                 false,
		"main.go:8:4: write /tmp/file: no space left on device":                                false,
		"other/main.go:1:1: invalid":                                                           false,
		"fork/exec /usr/lib/go/pkg/tool/linux_arm64/compile: resource temporarily unavailable": false,
	} {
		if got := submittedError(diagnostic{buf: []byte(text)}); got != want {
			t.Errorf("%q: got %t, want %t", text, got, want)
		}
	}
}

func TestDrain(t *testing.T) {
	var d diagnostic
	first := bytes.Repeat([]byte{'a'}, maxDiagnostic)
	if n, err := d.Write(first); n != len(first) || err != nil || d.truncated {
		t.Fatal("exact fit should be retained")
	}
	if n, err := d.Write([]byte("next")); n != 4 || err != nil || !d.truncated || !bytes.Equal(d.buf, first) {
		t.Fatal("overflow must be drained and marked")
	}
}
