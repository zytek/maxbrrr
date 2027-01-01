package main

import (
	"context"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"maxbrrr/pilot/internal/probes"
)

type observation struct {
	probes.Plan
	probes.Result
	HTTP          int
	RequestDigest string
}

func diagnostics(ctx context.Context) string {
	ctx, stop := context.WithTimeout(ctx, 5*time.Minute)
	defer stop()
	ctx = admit(ctx)
	root := "../.local/v2/" + stageID() + "-probes"
	check(os.Mkdir(root, 0700))
	fmt.Fprintln(os.Stderr, filepath.Base(root))
	trackStage(ctx, root, "Probes")
	var rows []observation
	zero := time.Now()
	for _, p := range probes.Plans() {
		check(ctx.Err())
		base := fmt.Sprintf("%s/%d-%s", root, p.Seed, p.Kind)
		data := p.BodyFor(active)
		o := observation{Plan: p, RequestDigest: digest(data)}
		var a attempt
		req, cancel := context.WithTimeout(ctx, 45*time.Second)
		_, err := dispatch(req, data, &a, base, zero, func(r io.Reader, t time.Time) (string, string) {
			o.Result = p.ReadFor(active, r, t)
			return "", ""
		})
		cancel()
		if err != "" {
			o.Outcome = err
			o.Service = a.Service
		}
		o.HTTP = a.HTTP
		rows = append(rows, o)
		atomicRecord(base+".result", o)
		if o.HTTP == 400 || o.HTTP == 404 || o.HTTP == 422 || fatalCode(o.HTTP) || fatalCode(o.StreamError) || o.Outcome == "identity" {
			panic("stopped probe")
		}
	}
	check(ctx.Err())
	atomicRecord(root+"/summary", map[string]any{"Protocol": probeVersion(), "Model": active.Canonical, "Route": active.Tag, "Seconds": time.Since(zero).Seconds(), "Attempts": rows})
	return filepath.Base(root)
}

func verifySeries(ctx context.Context, id string) string {
	root := "../.local/v2/" + id + "/"
	file, e := os.OpenFile(root+"audit", os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	check(e)
	ok := audit(ctx, file, []string{id})
	check(file.Sync())
	check(file.Close())
	if !ok {
		panic("incomplete audit, retain original evidence")
	}
	p := report(id, root+"audit")
	for _, b := range p.Blocks {
		if !b.Complete {
			panic("incomplete series")
		}
		for _, row := range b.Attempts {
			if row.Audit == "pending" {
				panic("missing holdout")
			}
		}
	}
	atomicRecord(root+"summary", p)
	return root + "audit"
}
func simple(parent context.Context, start time.Time, effort string) string {
	ctx, cancel := context.WithDeadline(parent, start.Add(30*time.Minute))
	defer cancel()
	probesID := diagnostics(ctx)
	mode := "screen"
	if effort == "low" {
		mode = "screen-low"
	}
	screen := hosted(ctx, mode)
	verifySeries(ctx, screen)
	check(ctx.Err())
	atomicRecord("../.local/v2/"+screen+"/simple", map[string]any{"Probes": probesID, "Screen": screen, "Seconds": time.Since(start).Seconds()})
	return screen
}
func campaign(start time.Time, mode string) {
	p := schedule(mode)
	ctx, cancel := context.WithDeadline(context.Background(), start.Add(6*time.Hour))
	defer cancel()
	ctx = beginCampaign(ctx, mode)
	screen := simple(ctx, start, p.Effort)
	direct := hosted(ctx, mode)
	firstAudit := verifySeries(ctx, direct)
	child := recoverPanel(ctx, direct, false)
	childAudit := verifySeries(ctx, child)
	policy(child, firstAudit, childAudit)
	check(ctx.Err())
	atomicRecord("../.local/v2/"+direct+"/campaign", map[string]any{"Screen": screen, "Direct": direct, "Static": child, "Seconds": time.Since(start).Seconds()})
	fmt.Fprintf(os.Stderr, "campaign completed %.3fs\n", time.Since(start).Seconds())
}
