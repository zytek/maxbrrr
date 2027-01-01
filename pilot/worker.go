package main

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"
)

var workerID = sync.OnceValue(func() string {
	var sum strings.Builder
	files := []string{"go.mod"}
	for _, dir := range []string{"laned", "buildgrade", "sqlgrade"} {
		paths, e := filepath.Glob("cmd/" + dir + "/*.go")
		check(e)
		if len(paths) == 0 {
			panic("missing worker sources")
		}
		files = append(files, paths...)
	}
	slices.Sort(files)
	for _, p := range files {
		fmt.Fprintf(&sum, "%s  %s\n", digest([]byte(read(p))), p)
	}
	return "pilot04-" + digest([]byte(sum.String()))
})

func guestCommand(ctx context.Context, command string) *exec.Cmd {
	socket := os.Getenv("PILOT_SOCKET")
	if socket == "" {
		panic("use bash pilot/run.sh")
	}
	cmd := exec.CommandContext(ctx, "ssh", "-F", filepath.Join(os.Getenv("HOME"), ".lima/maxbrrr/ssh.config"), "-S", socket, "-o", "ControlMaster=no", "-o", "ProxyCommand=false", "-o", "BatchMode=yes", "-o", "ForwardAgent=no", "-l", "benchmark", "lima-maxbrrr", "cd "+workerID()+" && "+command)
	cmd.Env = []string{"PATH=/usr/bin:/bin"}
	cmd.WaitDelay = 2 * time.Second
	return cmd
}
func preflight() {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	cmd := guestCommand(ctx, `test "pilot04-$(sha256sum worker.sha256 | cut -d" " -f1)" = "${PWD##*/}" &&
 test "$(go version)" = "go version go1.26.11 linux/arm64" &&
 test "$(dpkg-query -W -f='${Version}' libsqlite3-0 | cut -d- -f1)" = 3.46.1 &&
 sha256sum --quiet -c worker.sha256 && sha256sum --quiet -c warm.sha256 &&
 test -z "$(find cmd go.mod warm laned sqltest buildgrade sqlgrade -type l -print -quit)" &&
 test "$(find cmd go.mod warm laned sqltest buildgrade sqlgrade -type f | wc -l)" = "$(cat worker.sha256 warm.sha256 | wc -l)" &&
 sha256sum warm.sha256 && ./laned inspect`)
	out, e := cmd.Output()
	if e != nil {
		panic("worker unavailable or failed qualification, check pilot/setup.sh")
	}
	fmt.Fprint(os.Stderr, string(out))
}
