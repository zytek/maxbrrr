// Command buildgrade runs only inside a fresh, disposable Linux sandbox.
// The outer worker must enforce the PID namespace, cgroup, mounts, affinity,
// hard timeout and draining 4 MiB limit on each output stream.
package main

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"regexp"
	"runtime"
	"strings"
	"syscall"
	"time"
)

const (
	compileFailure = 120
	runFailure     = 121
	deadline       = 122
	infra          = 125
	maxDiagnostic  = 32 << 10
)

type phase int

const (
	cache phase = iota
	build
	solve
)

// Drain even after the cap. A truncated diagnostic cannot establish a
// submission error because an infrastructure failure could be hidden.
type diagnostic struct {
	buf       []byte
	truncated bool
}

func (d *diagnostic) Write(p []byte) (int, error) {
	n := min(len(p), maxDiagnostic-len(d.buf))
	d.buf = append(d.buf, p[:n]...)
	d.truncated = d.truncated || n < len(p)
	return len(p), nil
}

var sourceError = regexp.MustCompile(`(?m)^((\./|/work/)?main\.go:[0-9]+:|-buildmode=exe requires exactly one main package$|runtime\.main_main·f: function main is undeclared in the main package$)`)

func submittedError(d diagnostic) bool {
	if d.truncated || !sourceError.Match(d.buf) {
		return false
	}
	text := strings.ToLower(string(d.buf))
	for _, marker := range []string{
		"internal compiler error", "fatal error:", "panic:", "signal:",
		"no space left", "cannot allocate memory", "out of memory", "permission denied",
		"input/output error", "too many open files", "resource temporarily unavailable",
		"read-only file system", "disk quota exceeded", "failed to initialize build cache",
	} {
		if strings.Contains(text, marker) {
			return false
		}
	}
	return true
}

// A negative exit means that no normal exit status was observed. Never
// forward the submitted program's exit code as a worker status.
func status(stage phase, exit int, expired bool, d diagnostic) int {
	switch {
	case expired && (stage == build || stage == solve):
		return deadline
	case expired || exit < 0:
		return infra
	case exit == 0:
		return 0
	case stage == solve:
		return runFailure
	case stage == build && exit == 1 && submittedError(d):
		return compileFailure
	default:
		return infra
	}
}

func run(stage phase, budget time.Duration, input *os.File, path string, args ...string) int {
	ctx, cancel := context.WithTimeout(context.Background(), budget)
	defer cancel()
	cmd := exec.CommandContext(ctx, path, args...)
	if stage == build {
		cmd.Env = append(os.Environ(), "CGO_ENABLED=0", "GOTOOLCHAIN=local",
			"GOENV=off", "GOPROXY=off", "GOCACHE=/tmp/go-cache", "GOMAXPROCS=1")
	}
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	cmd.WaitDelay = 250 * time.Millisecond
	var d diagnostic
	if stage == solve {
		// Inherit the worker's capped pipes. Do not copy candidate-controlled
		// output into a buffer or interpret it as a diagnostic or status.
		cmd.Stdin, cmd.Stdout, cmd.Stderr = input, os.Stdout, os.Stderr
	} else {
		cmd.Stdout, cmd.Stderr = &d, &d
	}
	expired := false
	cmd.Cancel = func() error {
		err := syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		if errors.Is(err, syscall.ESRCH) {
			return os.ErrProcessDone
		}
		expired = err == nil
		return err
	}
	err := cmd.Run()
	// Run has joined the cancellation watcher. Clean up children left in
	// this group. The sandbox destroys the whole namespace on wrapper exit.
	if cmd.Process != nil {
		if e := syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL); e != nil && !errors.Is(e, syscall.ESRCH) {
			return infra
		}
	}
	if err != nil {
		if len(d.buf) > 0 {
			_, _ = os.Stderr.Write(d.buf)
		}
		var exit *exec.ExitError
		if !errors.As(err, &exit) && !expired {
			return infra
		}
	}
	return status(stage, cmd.ProcessState.ExitCode(), expired, d)
}

func grade(args []string) int {
	if runtime.GOOS != "linux" || os.Chdir("/work") != nil {
		return infra
	}
	dest := "/tmp/solution"
	if len(args) == 1 && args[0] == "--compile-only" {
		dest = "/work/solve"
	} else if len(args) != 0 {
		return infra
	}
	if info, err := os.Lstat("main.go"); err != nil || !info.Mode().IsRegular() {
		return infra
	}
	start := time.Now()
	if code := run(cache, 3*time.Second, nil, "/usr/bin/cp", "-as", "/warm/.", "/tmp/go-cache/"); code != 0 {
		return code
	}
	code := run(build, 10*time.Second, nil, "/usr/bin/go", "build", "-buildmode=exe", "-p", "1", "-o", dest, "main.go")
	if code != 0 || dest == "/work/solve" {
		return code
	}
	input, err := os.Open("/work/inputs")
	if err != nil {
		return infra
	}
	defer input.Close()
	return run(solve, max(10*time.Millisecond, 12*time.Second-time.Since(start)), input, dest)
}

func main() {
	os.Exit(grade(os.Args[1:]))
}
