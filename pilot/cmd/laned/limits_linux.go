package main

/*
#cgo LDFLAGS: -lseccomp
#define _GNU_SOURCE
#include <seccomp.h>
#include <errno.h>
#include <time.h>
#include <sched.h>
static int export_policy(int fd){
 scmp_filter_ctx c=seccomp_init(SCMP_ACT_ALLOW);
 if(!c) return -1;
 int rc=seccomp_rule_add(c,SCMP_ACT_ERRNO(EPERM),SCMP_SYS(sched_setaffinity),0);
 if(!rc) rc=seccomp_export_bpf(c,fd);
 seccomp_release(c);
 return rc;
}
static int placed(int lane){
 cpu_set_t set;
 if(sched_getaffinity(0,sizeof(set),&set)) return 0;
 if(lane>=0) return CPU_COUNT(&set)==1 && CPU_ISSET(lane,&set);
 for(int i=0;i<8;i++) if(!CPU_ISSET(i,&set)) return 0;
 return CPU_COUNT(&set);
}
static int blocked(void){
 cpu_set_t set; CPU_ZERO(&set);
 for(int i=0;i<8;i++) CPU_SET(i,&set);
 return sched_setaffinity(0,sizeof(set),&set)==-1 && errno==EPERM;
}
static double monotonic_seconds(void){
 struct timespec ts;
 if(clock_gettime(CLOCK_MONOTONIC,&ts)) return 0;
 return ts.tv_sec+ts.tv_nsec*1e-9;
}
*/
import "C"
import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

func monotonic() float64 { return float64(C.monotonic_seconds()) }
func policy(name string) {
	f, e := os.OpenFile(name, os.O_CREATE|os.O_WRONLY|os.O_EXCL, 0600)
	must(e)
	require(C.export_policy(C.int(f.Fd())) == 0)
	must(f.Close())
}

const cgroupRoot = "/sys/fs/cgroup"

func group() string {
	s := read("/proc/self/cgroup")
	require(strings.HasPrefix(s, "0::/") && !strings.Contains(s, "\n"))
	p := filepath.Join(cgroupRoot, s[4:])
	require(strings.HasPrefix(p, cgroupRoot+"/"))
	return p
}
func counter(name, key string) int64 {
	for _, line := range strings.Split(read(name), "\n") {
		f := strings.Fields(line)
		if len(f) >= 2 && f[0] == key {
			return number(f[1])
		}
	}
	panic("missing counter")
}
func healthy() bool {
	p := group()
	return counter(p+"/memory.events", "oom") == 0 && counter(p+"/memory.events", "oom_kill") == 0 && counter(p+"/pids.events", "max") == 0
}
func limits(scratch string, lane int) {
	p := group()
	cpu := strings.Fields(read(p + "/cpu.max"))
	require(len(cpu) == 2 && cpu[0] == cpu[1] && number(cpu[0]) > 0 && read(p+"/memory.max") == "1610612736" && read(p+"/memory.swap.max") == "0" && read(p+"/pids.max") == "128")
	require(C.placed(C.int(lane)) == 1 && healthy())
	var st syscall.Statfs_t
	must(syscall.Statfs(scratch, &st))
	require(st.Type == 0x01021994 && int64(st.Blocks)*st.Bsize == 64<<20 && st.Files == 4096)
}

type resources struct{ Cores, AvailableMiB, StorageMiB int64 }

func capacity() resources {
	cpus := int64(C.placed(-1))
	mem := counter("/proc/meminfo", "MemAvailable:") * 1024
	var st syscall.Statfs_t
	must(syscall.Statfs(".", &st))
	for p := group(); p != cgroupRoot; p = filepath.Dir(p) {
		q := strings.Fields(read(p + "/cpu.max"))
		if q[0] != "max" {
			cpus = min(cpus, number(q[0])/number(q[1]))
		}
		if m := read(p + "/memory.max"); m != "max" {
			mem = min(mem, number(m)-number(read(p+"/memory.current")))
		}
	}
	v := resources{cpus, mem >> 20, (int64(st.Bavail) * st.Bsize) >> 20}
	require(v.Cores >= 8 && v.AvailableMiB >= 13*1024 && v.StorageMiB >= 9*1024)
	return v
}
func probe(lane int) {
	require(lane >= 0 && lane < 8 && C.placed(C.int(lane)) == 1 && C.blocked() == 1)
	cmd := exec.Command("/usr/bin/taskset", "-cp", "0-7", strconv.Itoa(os.Getpid()))
	require(cmd.Run() != nil && cmd.ProcessState != nil && C.placed(C.int(lane)) == 1)
	require(os.Getuid() != 0)
	for _, p := range []string{"/home/benchmark", "/sys/fs/cgroup", "/etc/resolv.conf", "/root"} {
		_, e := os.Stat(p)
		require(os.IsNotExist(e))
	}
	a := monotonic()
	time.Sleep(350 * time.Millisecond)
	fmt.Println(a, monotonic())
}
func inspect() {
	before := capacity()
	for i := range 8 {
		defer lock(i).Close()
	}
	var wg sync.WaitGroup
	var spans [8]response
	for i := range spans {
		wg.Add(1)
		go func() { defer wg.Done(); spans[i] = execute(i, "probe", nil, nil, "") }()
	}
	wg.Wait()
	start, end := 0., math.MaxFloat64
	for i, r := range spans {
		if r.Code != 0 || r.Timeout || r.Truncated {
			fmt.Fprintf(os.Stderr, "probe %d failed (%d)\n", i, r.Code)
			panic("probe")
		}
		var a, b float64
		_, e := fmt.Sscan(string(r.Stdout), &a, &b)
		must(e)
		start = max(start, a)
		end = min(end, b)
	}
	require(start > 0 && end > start)
	r := execute(0, "sqltest", nil, nil, "")
	if r.Code != 0 || r.Timeout || r.Truncated || !strings.Contains(string(r.Stdout), "PASS") {
		fmt.Fprintf(os.Stderr, "synthetic SQL controls failed (%d) %.1000s %.500s\n", r.Code, r.Stdout, r.Stderr)
		panic("sql controls")
	}
	must(json.NewEncoder(os.Stdout).Encode(map[string]any{"before": before, "after": capacity(), "overlap_ms": (end - start) * 1000}))
}

// A lock follows the SSH process, whereas a scope can outlive it. Leave an
// exclusive marker until this exact scope is empty. A broken connection
// before verification stops subsequent admissions on the same lane.
func lease(dir, n string) (string, func()) {
	home, e := os.UserHomeDir()
	must(e)
	file := home + "/.pilot04-lane-" + n + ".active"
	unit := "maxbrrr-" + n + "-" + filepath.Base(dir) + ".scope"
	f, e := os.OpenFile(file, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	must(e)
	_, e = f.WriteString(unit + "\n")
	must(e)
	must(f.Sync())
	must(f.Close())
	return unit, func() {
		// No supervisor receipt means that scope membership is unknown.
		p := read(dir + "/group")
		require(strings.HasPrefix(p, cgroupRoot+"/") && filepath.Base(p) == unit)
		for range 600 {
			b, err := os.ReadFile(p + "/pids.current")
			if os.IsNotExist(err) || err == nil && strings.TrimSpace(string(b)) == "0" {
				must(os.Remove(file))
				return
			}
			time.Sleep(10 * time.Millisecond)
		}
		panic("lane still busy")
	}
}
func alone() bool {
	path := group() + "/cgroup.procs"
	for range 100 {
		if read(path) == strconv.Itoa(os.Getpid()) {
			return true
		}
		time.Sleep(5 * time.Millisecond)
	}
	return false
}
