// Command laned grades a single job in the dedicated, unprivileged Linux VM.
// It never receives a URL, key, expected output or caller-selected command.
package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"syscall"
	"time"
	"unicode/utf8"
)

const maxOutput = 4 << 20

type job struct {
	Nonce  string `json:"nonce"`
	Answer string `json:"answer"`
	Inputs []byte `json:"inputs"`
	Lane   *int   `json:"lane"`
	SQL    *bool  `json:"sql"`
}
type response struct {
	Request   string  `json:"request"`
	Code      int     `json:"code"`
	Timeout   bool    `json:"timeout"`
	Truncated bool    `json:"truncated"`
	Start     float64 `json:"start"`
	Seconds   float64 `json:"seconds"`
	Stdout    []byte  `json:"stdout"`
	Stderr    []byte  `json:"stderr"`
}

func must(e error) {
	if e != nil {
		panic(e)
	}
}
func require(ok bool) {
	if !ok {
		panic("worker invariant")
	}
}
func read(name string) string        { b, e := os.ReadFile(name); must(e); return string(bytes.TrimSpace(b)) }
func write(name string, data []byte) { must(os.WriteFile(name, data, 0600)) }
func number(s string) int64          { v, e := strconv.ParseInt(s, 10, 64); must(e); return v }
func lock(i int) *os.File {
	require(i >= 0 && i < 8)
	h, e := os.UserHomeDir()
	must(e)
	f, e := os.OpenFile(fmt.Sprintf("%s/.pilot02-lane-%d", h, i), os.O_CREATE|os.O_WRONLY, 0600)
	must(e)
	must(syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB))
	return f
}
func main() {
	syscall.Umask(0077)
	defer func() {
		if recover() != nil {
			fmt.Fprintln(os.Stderr, "trusted worker failure")
			os.Exit(125)
		}
	}()
	require(len(os.Args) > 1)
	switch os.Args[1] {
	case "supervise":
		os.Exit(supervise(os.Args[2:]))
	case "probe":
		probe(int(number(os.Args[2])))
	case "inspect":
		inspect()
	case "profile":
		profile()
	case "grade":
		wire, e := io.ReadAll(io.LimitReader(os.Stdin, 10_000_001))
		must(e)
		j := decode(wire)
		defer lock(*j.Lane).Close()
		mode := "build"
		if *j.SQL {
			mode = "query"
		}
		r := execute(*j.Lane, mode, []byte(j.Answer), j.Inputs, "")
		r.Request = fmt.Sprintf("%x", sha256.Sum256(wire))
		must(json.NewEncoder(os.Stdout).Encode(r))
	default:
		panic("unsupported")
	}
}
func decode(wire []byte) job {
	require(len(wire) <= 10_000_000 && utf8.Valid(wire))
	keys := map[string]bool{"nonce": true, "inputs": true, "answer": true, "lane": true, "sql": true}
	scan := json.NewDecoder(bytes.NewReader(wire))
	tok, err := scan.Token()
	must(err)
	require(tok == json.Delim('{'))
	for scan.More() {
		key, err := scan.Token()
		must(err)
		require(keys[key.(string)])
		delete(keys, key.(string))
		var raw json.RawMessage
		must(scan.Decode(&raw))
		require(!bytes.Equal(raw, []byte("null")))
	}
	require(len(keys) == 0)
	var j job
	d := json.NewDecoder(bytes.NewReader(wire))
	d.DisallowUnknownFields()
	must(d.Decode(&j))
	require(d.Decode(new(any)) == io.EOF && j.SQL != nil && j.Lane != nil && *j.Lane >= 0 && *j.Lane < 8 && len(j.Answer) <= 256_000 && len(j.Inputs) > 0)
	id, e := hex.DecodeString(j.Nonce)
	must(e)
	require(len(id) == 16)
	return j
}

// Keep draining after the cap. Bounded memory and no blocked writers.
type stream struct {
	data []byte
	cut  bool
}

func (s *stream) Write(p []byte) (int, error) {
	n := min(len(p), maxOutput-len(s.data))
	s.data = append(s.data, p[:n]...)
	s.cut = s.cut || n < len(p)
	return len(p), nil
}

const mountScratch = `
/usr/bin/mount -in -t tmpfs -o size=67108864,nr_inodes=4096,mode=0700,nosuid,nodev tmpfs "$1"
shift
exec /usr/bin/setpriv --ambient-caps=-all --inh-caps=-all "$@"
`

func execute(lane int, mode string, answer, inputs []byte, artifact string) response {
	require(lane >= 0 && lane < 8)
	dir, e := os.MkdirTemp("/tmp", "mb-")
	must(e)
	defer os.RemoveAll(dir)
	must(os.Mkdir(dir+"/scratch", 0700))
	write(dir+"/answer", answer)
	write(dir+"/inputs", inputs)
	policy(dir + "/bound.bpf")
	me, e := os.Executable()
	must(e)
	delay := 15
	if mode == "probe" || mode == "run" {
		delay = 5
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(delay)*time.Second)
	defer cancel()
	n := strconv.Itoa(lane)
	unit, release := lease(dir, n)
	cmd := exec.CommandContext(ctx, "/usr/bin/systemd-run", "--unit="+unit, "--user", "--scope", "--quiet", "--collect", "--expand-environment=no", "--no-ask-password",
		"-p", "CPUQuota=100%", "-p", "MemoryMax=1536M", "-p", "MemorySwapMax=0", "-p", "TasksMax=128", "-p", fmt.Sprintf("RuntimeMaxSec=%ds", delay+2), "-p", "TimeoutStopSec=1s", "--",
		"/usr/bin/unshare", "--map-current-user", "--mount", "--keep-caps", "/usr/bin/taskset", "-c", n,
		"/usr/bin/bash", "-ec", mountScratch, "mount-scratch", dir+"/scratch", me, "supervise", dir, n, mode, artifact)
	cmd.Dir = "/"
	cmd.Env = []string{"PATH=/usr/bin:/bin", fmt.Sprintf("XDG_RUNTIME_DIR=/run/user/%d", os.Getuid())}
	cmd.WaitDelay = 2 * time.Second
	var out, errout stream
	cmd.Stdout = &out
	cmd.Stderr = &errout
	t := time.Now()
	start := monotonic()
	err := cmd.Run()
	release()
	code := 125
	if cmd.ProcessState != nil {
		observed := cmd.ProcessState.ExitCode()
		if err == nil || observed > 0 {
			// A missing or mismatched private completion receipt, even with an
			// apparent zero exit, is always an infrastructure failure.
			if b, err := os.ReadFile(dir + "/done"); err == nil && string(b) == strconv.Itoa(observed) {
				code = observed
			}
		}
	}
	return response{Code: code, Timeout: ctx.Err() != nil, Truncated: out.cut || errout.cut, Start: start, Seconds: time.Since(t).Seconds(), Stdout: append([]byte{}, out.data...), Stderr: append([]byte{}, errout.data[:min(4096, len(errout.data))]...)}
}
func stage(file, to string, limit int64, perm os.FileMode) {
	f, e := os.OpenFile(file, os.O_RDONLY|syscall.O_NOFOLLOW, 0)
	must(e)
	defer f.Close()
	info, e := f.Stat()
	must(e)
	require(info.Mode().IsRegular() && info.Size() <= limit && info.Sys().(*syscall.Stat_t).Nlink == 1)
	dst, e := os.OpenFile(to, os.O_WRONLY|os.O_CREATE|os.O_EXCL, perm)
	must(e)
	n, e := io.Copy(dst, io.LimitReader(f, limit+1))
	must(e)
	must(dst.Close())
	require(n == info.Size())
}
func supervise(args []string) int {
	require(len(args) == 4)
	dir, n, mode, artifact := args[0], args[1], args[2], args[3]
	require(number(n) >= 0 && number(n) < 8)
	write(dir+"/group", []byte(group()))
	scratch := dir + "/scratch"
	limits(scratch, int(number(n)))
	path, e := os.Executable()
	must(e)
	base := filepath.Dir(path)
	driver := "buildgrade"
	var extra []string
	switch mode {
	case "build", "compile":
		stage(dir+"/answer", scratch+"/main.go", 256000, 0600)
		if mode == "compile" {
			extra = []string{"--compile-only"}
		}
	case "query":
		driver = "sqlgrade"
		stage(dir+"/answer", scratch+"/answer.sql", 256000, 0600)
	case "probe":
		driver = "laned"
		extra = []string{"probe", n}
	case "sqltest":
		driver = "sqltest"
	case "run":
		stage(artifact, scratch+"/solve", 64<<20, 0700)
	default:
		return 125
	}
	stage(dir+"/inputs", scratch+"/inputs", 10_000_000, 0600)
	command := []string{"/driver"}
	if mode == "run" {
		command = []string{"/work/solve"}
	}
	argv := []string{"--core=0", "--fsize=67108864", "--nofile=1024", "--", "/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--assert-userns-disabled", "--cap-drop", "ALL", "--die-with-parent", "--new-session", "--hostname", "sandbox", "--clearenv",
		"--ro-bind", "/usr/bin", "/usr/bin", "--ro-bind", "/usr/lib", "/usr/lib", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib", "--proc", "/proc", "--dev", "/dev", "--size", "536870912", "--tmpfs", "/tmp", "--dir", "/tmp/home", "--bind", scratch, "/work", "--ro-bind", base + "/warm", "/warm", "--ro-bind", dir + "/bound.bpf", "/bound.bpf", "--ro-bind", base + "/" + driver, "/driver", "--remount-ro", "/"}
	for _, v := range [][2]string{{"PATH", "/usr/bin:/bin"}, {"HOME", "/tmp/home"}, {"SHELL", "/bin/bash"}, {"LANG", "C.UTF-8"}, {"TZ", "UTC"}, {"TERM", "dumb"}, {"CGO_ENABLED", "0"}, {"GOTOOLCHAIN", "local"}, {"GOPROXY", "off"}, {"GOCACHE", "/tmp/go-cache"}, {"GOMAXPROCS", "1"}} {
		argv = append(argv, "--setenv", v[0], v[1])
	}
	argv = append(argv, "--chdir", "/work", "--", "/usr/bin/setpriv", "--no-new-privs", "--seccomp-filter", "/bound.bpf", "--")
	cmd := exec.Command("/usr/bin/prlimit", append(append(argv, command...), extra...)...)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if mode == "run" {
		f, e := os.Open(scratch + "/inputs")
		must(e)
		defer f.Close()
		cmd.Stdin = f
	}
	err := cmd.Run()
	if cmd.ProcessState == nil {
		return 125
	}
	code := cmd.ProcessState.ExitCode()
	if code < 0 || err != nil && code == 0 || !alone() || !healthy() {
		return 125
	}
	// This export exists only for trusted compiler output. Never export
	// from a sandbox that executed the submitted program.
	if code == 0 && mode == "compile" {
		stage(scratch+"/solve", artifact, 64<<20, 0700)
	}
	write(dir+"/done", []byte(strconv.Itoa(code)))
	return code
}
