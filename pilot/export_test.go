package main

import (
	"fmt"
	"os"
	"strings"
	"testing"
	"time"

	"maxbrrr/pilot/internal/probes"
)

func TestProbeProjection(t *testing.T) {
	root := t.TempDir() + "/"
	s := probeSeries{Protocol: probeVersion(), Model: active.Canonical, Route: active.Tag, Seconds: 10}
	for _, p := range probes.Plans() {
		base := fmt.Sprintf("%s%d-%s", root, p.Seed, p.Kind)
		raw := "data: {\"model\":\"" + active.Canonical + "\",\"provider\":\"Featherless\",\"choices\":[{\"index\":0,\"delta\":{\"content\":\"PRIVATE-TEXT\"},\"finish_reason\":\"length\"}]}\n\ndata: [DONE]\n\n"
		o := observation{Plan: p, RequestDigest: digest(p.BodyFor(active)), HTTP: 200}
		o.Result = p.ReadFor(active, strings.NewReader(raw), time.Now().Add(-time.Second))
		check(os.WriteFile(base+".stream", []byte(raw), 0600))
		check(os.WriteFile(base+".request", p.BodyFor(active), 0600))
		atomicRecord(base+".result", o)
		s.Attempts = append(s.Attempts, o)
	}
	atomicRecord(root+"summary", s)
	projection := string(encode(checkedProbes(root)))
	if strings.Contains(projection, "PRIVATE-TEXT") || strings.Contains(projection, root) {
		t.Fatal("unreviewed data in projection")
	}
	check(os.WriteFile(root+"198-speed.stream", []byte("altered"), 0600))
	defer func() {
		if recover() == nil {
			t.Fatal("accepted altered probe")
		}
	}()
	checkedProbes(root)
}
