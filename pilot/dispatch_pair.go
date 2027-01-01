package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const dualVersion = "local-pair-v4"

type blockPlan struct {
	Kind                    string
	Width, Seed, Mask, Swap int
}
type dualPlan struct {
	Holdouts                                  map[string]string
	Version, Build, Profile, Schedule, Worker string
	Config                                    pairConfig
	Design                                    design
	Tasks                                     map[string]taskIdentity
	Blocks                                    []blockPlan
}

func planPair(profile string, c pairConfig) dualPlan {
	p := dualPlan{Holdouts: map[string]string{}, Version: dualVersion, Profile: profile, Config: c, Build: buildID(), Tasks: map[string]taskIdentity{}}
	mode := "standard"
	if profile == "standard5" {
		mode += "5"
	}
	if c.Effort == "low" {
		mode += "-low"
	}
	d := schedule(mode)
	add := func(kind string, w, seed, mask, swap int) {
		p.Blocks = append(p.Blocks, blockPlan{kind, w, seed, mask, swap})
	}
	switch profile {
	case "simulate", "check":
		// Two mirrored sets. Each side occupies each lane group alone and paired.
		for i := range 2 {
			add("solo", 4, 301, 1<<i, i)
			add("paired", 4, 301, 3, i)
			add("paired", 4, 301, 3, 1-i)
			add("solo", 4, 301, 1<<(1-i), i)
		}
	case "screen":
		d = schedule("screen")
		for i := range 3 {
			add("screen", 1, 198+i, 3, i%2)
		}
	case "capability", "extended":
		d.Names = []string{"parser", "algorithm", "envelope"}
		if profile == "extended" {
			d.Names = []string{"planner", "patch"}
		}
		d.RequestTime = 900 * time.Second
		for i := range 3 {
			add(profile, 1, 301+i, 3, i%2)
		}
	case "standard", "standard5":
		for i, widths := range d.Orders {
			for _, w := range widths {
				add("first", w, d.First+i, 3, i%2)
			}
		}
		// A separate repeat is deliberately excluded from the first-pass denominator.
		add("repeat", 1, d.First, 3, 1)
		for _, b := range slices.Clone(p.Blocks) {
			if b.Kind == "first" {
				add("static", b.Width, b.Seed+1000, 3, b.Swap)
			}
		}
	default:
		panic("unsupported paired profile")
	}
	d.Effort = c.Effort
	p.Design = d
	for _, n := range d.Names {
		t := load(n)
		p.Tasks[n] = identity(t)
		p.Holdouts[n] = holdout(t).ID
	}
	p.Schedule = digest(encode([]any{dualVersion, d, p.Blocks, p.Tasks, p.Holdouts}))
	return p
}

type pairCell struct {
	OverBudget                                                    bool
	Task, TaskID, AuditID, Workload, Wire, Outcome, Audit, Format string
	Lane, HTTP                                                    int
	Dispatch, Service, Wait, Grading, End                         float64
	First, Visible                                                *float64
	Usage                                                         *usage
}
type workItem struct {
	t         task
	base, src string
	row       pairCell
}

func cellPath(root string, i, side int, name string) string {
	return fmt.Sprintf("%s/%03d-%d-%s", root, i, side, name)
}
func pairTasks(p dualPlan, root string, i, side int) []task {
	b := p.Blocks[i]
	if b.Mask&(1<<side) == 0 {
		return nil
	}
	var list []task
	for _, n := range p.Design.Names {
		t := load(n)
		if identity(t) != p.Tasks[n] || holdout(t).ID != p.Holdouts[n] {
			panic("task drift")
		}
		if b.Kind == "static" {
			k := slices.IndexFunc(p.Blocks, func(x blockPlan) bool { return x.Kind == "first" && x.Seed == b.Seed-1000 && x.Width == b.Width })
			if k < 0 || k >= i {
				panic("unlinked revision")
			}
			base := cellPath(root, k, side, n)
			prior := verifiedPairCell(base, t, p, p.Blocks[k], side)
			if prior.Outcome == "pass" || prior.Format == "absent" || unresolved(publicRow{Outcome: prior.Outcome}) {
				continue
			}
			t.Prior = read(base + ".answer")
		}
		list = append(list, t)
	}
	return list
}

type gradeFunc func(task, string, int, string) grade

func evaluateItem(item workItem, lane int, zero time.Time, gradeOne gradeFunc) pairCell {
	t, r := item.t, item.row
	r.Lane = lane
	at := time.Now()
	r.Wait = max(0, at.Sub(zero).Seconds()-r.Dispatch-r.Service)
	primary := gradeOne(t, item.src, lane, item.base)
	atomicRecord(item.base+".grade", primary)
	r.Outcome = primary.Status
	if primary.Status != "infra" {
		h := holdout(t)
		r.AuditID = h.ID
		g := gradeOne(h, item.src, lane, item.base+".hold")
		atomicRecord(item.base+".audit", g)
		r.Audit = g.Status
	}
	r.Grading = time.Since(at).Seconds()
	r.End = time.Since(zero).Seconds()
	return r
}

// Width is the number of HTTP requests. Each endpoint has a bounded,
// independent four-lane grading pool. Both drains include the audit.
func executePair(ctx context.Context, root string, p dualPlan, i int, ends [2]localEndpoint, gradeOne gradeFunc) bool {
	return dispatchBlock(ctx, root, p, i, ends, gradeOne, func(ctx context.Context) bool { return fullOpportunity(ctx, time.Now(), p.Design.RequestTime) })
}
func dispatchBlock(ctx context.Context, root string, p dualPlan, i int, ends [2]localEndpoint, gradeOne gradeFunc, canAdmit func(context.Context) bool) bool {
	b := p.Blocks[i]
	ctx, stop := context.WithCancel(ctx)
	defer stop()
	var closed atomic.Bool
	var once sync.Once
	reason := "completed"
	fatal := func(s string) { once.Do(func() { reason = s; stop() }) }
	var zero time.Time
	var ready, all sync.WaitGroup
	release := make(chan struct{})
	var drains [2]float64
	for side := range 2 {
		tasks := pairTasks(p, root, i, side)
		if len(tasks) == 0 {
			continue
		}
		group := 4 * (side ^ b.Swap)
		jobs := make(chan task, len(tasks))
		for _, t := range tasks {
			jobs <- t
		}
		close(jobs)
		grades := make(chan workItem, 4)
		var workers, clients sync.WaitGroup
		for j := range 4 {
			workers.Go(func() {
				for item := range grades {
					row := evaluateItem(item, group+j, zero, gradeOne)
					atomicRecord(item.base+".done", row)
					if row.Outcome == "infra" || row.Audit == "infra" {
						fatal("grader")
						return
					}
				}
			})
		}
		for range min(b.Width, len(tasks)) {
			ready.Add(1)
			clients.Go(func() {
				ready.Done()
				<-release
				for t := range jobs {
					if closed.Load() || !canAdmit(ctx) {
						closed.Store(true)
						return
					}
					base := cellPath(root, i, side, t.Name)
					a := attempt{Limit: p.Design.Limit}
					data := localPayload(ends[side].deployment, t, b.Seed, p.Design)
					atomicRecord(base+".request", json.RawMessage(data))
					r := pairCell{Task: t.Name, TaskID: t.ID, Workload: digest(payload(t, b.Seed, p.Design.Effort, p.Design.Limit)), Wire: digest(data), Lane: -1, Format: "absent", Audit: "absent"}
					src, status := ends[side].generate(ctx, data, base, zero, p.Design.RequestTime, &a)
					r.HTTP, r.Dispatch, r.Service, r.Usage, r.First, r.Visible = a.HTTP, a.Dispatch, a.Service, a.Usage, a.First, a.Visible
					r.OverBudget = exceeds(a.Usage, p.Design.Limit)
					if status != "" {
						r.Outcome = status
						r.End = time.Since(zero).Seconds()
						atomicRecord(base+".done", r)
						if status == "stage_deadline" {
							closed.Store(true)
							return
						}
						if status == "identity" || status == "capacity" || fatalCode(a.HTTP) || fatalCode(a.StreamError) {
							fatal(status)
							return
						}
						continue
					}
					check(os.WriteFile(base+".answer", []byte(src), 0600))
					r.Format = "bare"
					if clean(src) != strings.TrimSpace(src) {
						r.Format = "fenced"
					}
					select {
					case grades <- workItem{t, base, src, r}:
					case <-ctx.Done():
						return
					}
				}
			})
		}
		all.Go(func() { clients.Wait(); close(grades); workers.Wait(); drains[side] = time.Since(zero).Seconds() })
	}
	ready.Wait()
	zero = time.Now()
	close(release)
	all.Wait()
	if reason == "completed" {
		switch {
		case ctx.Err() == context.Canceled:
			reason = "cancelled"
		case closed.Load() || ctx.Err() != nil:
			reason = "deadline"
		}
	}
	ok := reason == "completed"
	atomicRecord(filepath.Join(root, fmt.Sprintf("%03d.drain", i)), sealBlock(root, p, i, reason, drains))
	return ok
}

type pairDrain struct {
	Reason   string
	Complete bool
	Binding  string
	Seconds  [2]float64
}

// Bind private receipts to the exact plan, side, block and all request,
// terminal and stream records. Replaying a receipt from another block fails.
func sealBlock(root string, p dualPlan, i int, reason string, drains [2]float64) pairDrain {
	ids := []string{digest(encode([]any{p, i, reason, drains}))}
	for side := range 2 {
		for _, n := range p.Design.Names {
			base := cellPath(root, i, side, n)
			for _, ext := range []string{".request", ".done", ".stream", ".answer", ".grade", ".guest", ".audit", ".hold.guest"} {
				v := "absent"
				if exists(base + ext) {
					v = digest([]byte(read(base + ext)))
				}
				ids = append(ids, v)
			}
		}
	}
	return pairDrain{reason, reason == "completed", digest(encode(ids)), drains}
}

type pairEnd struct {
	Seconds float64
	Binding string
}

func finishPair(root string, p dualPlan, seconds float64) pairEnd {
	ids := []string{digest(encode([]any{p, seconds}))}
	for i := range p.Blocks {
		ids = append(ids, digest([]byte(read(fmt.Sprintf("%s/%03d.drain", root, i)))))
	}
	return pairEnd{seconds, digest(encode(ids))}
}

func startPair(profile, filename string, started time.Time) string {
	var cfg pairConfig
	if profile == "simulate" {
		cfg.Effort = "low"
		var tasks []task
		for _, n := range schedule("standard").Names {
			tasks = append(tasks, load(n))
		}
		for side := range 2 {
			d, closeServer := localFixture(side, tasks)
			defer closeServer()
			cfg.Sides = append(cfg.Sides, d)
		}
	} else {
		dec := json.NewDecoder(strings.NewReader(read(filename)))
		dec.DisallowUnknownFields()
		check(dec.Decode(&cfg))
		if dec.Decode(new(any)) != io.EOF {
			panic("unexpected trailing configuration")
		}
	}
	cfg.validate()
	p := planPair(profile, cfg)
	p.Worker = installedID()
	id := time.Now().UTC().Format("20060102T150405.000000Z") + "-pair"
	root := stageRoot(id)
	check(os.Mkdir(root, 0700))
	atomicRecord(root+"plan", p)
	fmt.Fprintln(os.Stderr, id)
	budget := 6 * time.Hour
	if profile == "screen" {
		budget = 30 * time.Minute
	}
	ctx, cancel := context.WithDeadline(context.Background(), started.Add(budget))
	defer cancel()
	var ends [2]localEndpoint
	for side, d := range cfg.Sides {
		ends[side] = connectLocal(ctx, d)
		defer ends[side].http.CloseIdleConnections()
	}
	for i, b := range p.Blocks {
		if !executePair(ctx, root, p, i, ends, run) {
			return id
		}
		fmt.Fprintf(os.Stderr, "%d/%d %s C%d\n", i+1, len(p.Blocks), b.Kind, b.Width)
	}
	atomicRecord(root+"elapsed", finishPair(root, p, time.Since(started).Seconds()))
	return id
}
