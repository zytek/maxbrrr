package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"maxbrrr/pilot/internal/probes"
	"maxbrrr/pilot/internal/routecheck"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const model = routecheck.Model
const canonical = routecheck.Canonical
const api = routecheck.API

var client = &http.Client{Transport: &http.Transport{DisableCompression: true, MaxConnsPerHost: 4, MaxIdleConnsPerHost: 4}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }, Timeout: 270 * time.Second}

type usage = probes.Counters

type attempt struct {
	Name, ID, Request, Version, Effort          string
	AllowanceSeconds                            int
	Limit, Width, Seed, Lane, HTTP, StreamError int
	Dispatch, Service, End                      float64
	First, Visible                              *float64
	Model, Provider                             bool
	Usage                                       *usage
	Grade                                       grade
}
type frame struct {
	Model, Provider string
	Error           json.RawMessage
	Choices         []struct {
		Index int
		Delta struct {
			Content, Reasoning string
			Alias              string `json:"reasoning_content"`
		}
		Finish string `json:"finish_reason"`
	}
	Usage *json.RawMessage
}

func stream(body io.Reader, a *attempt, start time.Time) (string, string) {
	return streamFor(body, a, start, "")
}
func streamFor(body io.Reader, a *attempt, start time.Time, localModel string) (string, string) {
	scan := bufio.NewScanner(body)
	scan.Buffer(make([]byte, 65536), 2<<20)
	// ScanLines otherwise treats a frame cut off by a network read error
	// as a complete final line and incorrectly reports malformed JSON.
	scan.Split(func(data []byte, final bool) (int, []byte, error) {
		if final && scan.Err() != nil && !bytes.Contains(data, []byte{'\n'}) {
			return 0, nil, scan.Err()
		}
		return bufio.ScanLines(data, final)
	})
	var answer strings.Builder
	var tracker probes.UsageTracker
	var latest *usage
	a.Usage = nil
	finish := ""
	for scan.Scan() {
		line := scan.Text()
		if line == "" || strings.HasPrefix(line, ":") {
			continue
		}
		if !strings.HasPrefix(line, "data:") {
			return "", "protocol"
		}
		data := strings.TrimSpace(line[5:])
		if data == "[DONE]" {
			if (localModel == "" && !a.Provider) || !a.Model {
				return "", "identity"
			}
			a.Usage = latest
			if finish == "length" {
				return "", "length"
			}
			if finish != "stop" || answer.Len() == 0 {
				return "", "protocol"
			}
			return answer.String(), ""
		}
		var f frame
		if json.Unmarshal([]byte(data), &f) != nil || len(f.Choices) > 1 {
			return "", "protocol"
		}
		if localModel == "" && f.Provider != "" {
			if f.Provider != routecheck.Provider {
				return "", "identity"
			}
			a.Provider = true
		}
		if f.Model != "" {
			if localModel != "" && f.Model != localModel || localModel == "" && f.Model != model && f.Model != canonical {
				return "", "identity"
			}
			a.Model = true
		}
		if len(f.Error) > 0 && string(f.Error) != "null" {
			var incident struct{ Code int }
			if json.Unmarshal(f.Error, &incident) != nil || incident.Code < 400 || incident.Code > 599 {
				return "", "protocol"
			}
			a.StreamError = incident.Code
			return "", "provider_error"
		}
		if len(f.Choices) == 1 {
			c := f.Choices[0]
			if c.Delta.Alias != "" {
				if c.Delta.Reasoning != "" && c.Delta.Reasoning != c.Delta.Alias {
					return "", "protocol"
				}
				c.Delta.Reasoning = c.Delta.Alias
			}
			if c.Index != 0 || finish != "" && (c.Delta.Content != "" || c.Delta.Reasoning != "" || (c.Finish != "" && (c.Finish != finish || f.Usage == nil))) {
				return "", "protocol"
			}
			now := time.Since(start).Seconds()
			if c.Delta.Content != "" || c.Delta.Reasoning != "" {
				if a.First == nil {
					a.First = &now
				}
				latest = nil
			}
			if c.Delta.Content != "" {
				if a.Visible == nil {
					a.Visible = &now
				}
				answer.WriteString(c.Delta.Content)
			}
			if c.Finish != "" {
				finish = c.Finish
			}
		}
		if f.Usage != nil {
			latest = tracker.Observe(*f.Usage)
		}
	}
	return "", "incomplete"
}
func payload(t task, seed int, effort string, limit int) []byte {
	messages := []map[string]string{{"role": "user", "content": t.Prompt}}
	if t.Prior != "" {
		messages = append(messages, map[string]string{"role": "assistant", "content": t.Prior}, map[string]string{"role": "user", "content": revisionPrompt})
	}
	return encode(map[string]any{
		"model": model, "messages": messages, "stream": true, "max_tokens": limit,
		"temperature": 1.0, "top_p": 0.95, "top_k": 20, "seed": seed,
		"reasoning": map[string]string{"effort": effort},
		"provider":  map[string]any{"only": []string{routecheck.Tag}, "quantizations": []string{routecheck.Quantization}, "allow_fallbacks": false, "require_parameters": true, "data_collection": "deny"},
	})
}
func generate(ctx context.Context, t task, a *attempt, base string, zero time.Time) (string, string) {
	data := payload(t, a.Seed, a.Effort, a.Limit)
	a.Request = digest(data)
	return dispatch(ctx, data, a, base, zero, func(body io.Reader, start time.Time) (string, string) { return stream(body, a, start) })
}
func dispatch(ctx context.Context, data []byte, a *attempt, base string, zero time.Time, parse func(io.Reader, time.Time) (string, string)) (answer, reason string) {
	check(requestWindow(ctx).Validate(data))
	check(os.WriteFile(base+".request", data, 0600))
	req, e := http.NewRequestWithContext(ctx, "POST", api+"/chat/completions", bytes.NewReader(data))
	check(e)
	req.Header.Set("Authorization", "Bearer "+os.Getenv("OPENROUTER_API_KEY"))
	req.Header.Set("Content-Type", "application/json")
	file, e := os.OpenFile(base+".stream", os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	check(e)
	defer file.Close()
	start := time.Now()
	if a.AllowanceSeconds > 0 {
		limit := time.Duration(a.AllowanceSeconds) * time.Second
		if !fullOpportunity(ctx, start, limit) {
			return "", "stage_deadline"
		}
		request, finish := context.WithDeadline(ctx, start.Add(limit))
		defer finish()
		defer func() { reason = interruption(ctx, request, reason) }()
		req = req.WithContext(request)
	}
	a.Dispatch = start.Sub(zero).Seconds()
	defer func() { a.Service = time.Since(start).Seconds() }()
	res, e := client.Do(req)
	if e != nil {
		return "", "transport"
	}
	defer res.Body.Close()
	a.HTTP = res.StatusCode
	if res.StatusCode != 200 {
		_, _ = io.Copy(file, io.LimitReader(res.Body, 65536))
		return "", "http"
	}
	return parse(io.TeeReader(io.LimitReader(res.Body, 32<<20), file), start)
}

// The window belongs to one catalog admission. A missing admission has a
// zero window, so dispatch fails closed even when a caller drops the context.
type windowKey struct{}

func requestWindow(ctx context.Context) routecheck.Window {
	window, _ := ctx.Value(windowKey{}).(routecheck.Window)
	return window
}

func admit(ctx context.Context) context.Context {
	if os.Getenv("OPENROUTER_API_KEY") == "" || os.Getenv("PILOT_SOCKET") == "" {
		panic("use hosted.sh")
	}
	check(ctx.Err())
	window, err := routecheck.Lookup(ctx)
	check(err)
	for _, plan := range probes.Plans() {
		check(window.Validate(plan.Body()))
	}
	for _, n := range []string{"delta", "ledger"} {
		if _, ok := cutoff(ctx, time.Now(), time.Second); !ok {
			panic("insufficient admission budget")
		}
		t := load(n)
		if run(t, t.Ref, 0, "").Status != "pass" {
			panic("reference admission failed")
		}
	}
	return context.WithValue(ctx, windowKey{}, window)
}
func hosted(parent context.Context, mode string) string {
	parent = admit(parent)
	root := "../.local/v2/" + time.Now().UTC().Format("20060102T150405.000000Z") + "-" + mode
	check(os.Mkdir(root, 0700))
	fmt.Fprintln(os.Stderr, filepath.Base(root))
	kind := "Screen"
	if isPanel(mode) {
		kind = "Direct"
	}
	trackStage(parent, root, kind)
	plan := schedule(mode)
	tasks := make([]task, len(plan.Names))
	for i, n := range plan.Names {
		tasks[i] = load(n)
	}
	effort, orders, budget := plan.Effort, plan.Orders, plan.Budget
	ctx, cancel := context.WithTimeout(parent, budget)
	defer cancel()
	check(os.WriteFile(root+"/manifest", encode([]any{model, canonical, effort, orders, tasks, read("hosted.go"), plan, installedID(), protocol, buildID(), digest(encode(plan))}), 0600))
	for j, widths := range orders {
		for _, w := range widths {
			seed := plan.First + j
			runBlock(ctx, root, tasks, seed, w, plan)

		}
	}
	return filepath.Base(root)
}

func runBlock(ctx context.Context, root string, tasks []task, seed, w int, plan design) {
	// Reject an oversized revision before any lane starts a paid request.
	if fullOpportunity(ctx, time.Now(), plan.RequestTime) {
		for _, t := range tasks {
			check(requestWindow(ctx).Validate(payload(t, seed, plan.Effort, plan.Limit)))
		}
	}
	jobs := make(chan task, len(tasks))
	for _, t := range tasks {
		jobs <- t
	}
	close(jobs)
	var wg sync.WaitGroup
	block, stop := context.WithCancel(ctx)
	defer stop()
	var once sync.Once
	var controls atomic.Int32
	var noBudget atomic.Bool
	status := "completed"
	abort := func(cause string) { once.Do(func() { status = cause; stop() }) }
	zero := time.Now()
	for lane := range w {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for t := range jobs {
				limit := plan.RequestTime
				if !fullOpportunity(block, time.Now(), limit) {
					noBudget.Store(true)
					return
				}
				if block.Err() != nil {
					return
				}
				a := attempt{Name: t.Name, ID: t.ID, Seed: seed, Width: w, Lane: lane, Effort: plan.Effort, Limit: plan.Limit, Version: protocol, AllowanceSeconds: int(limit / time.Second)}
				base := fmt.Sprintf("%s/%d-c%d-%s", root, seed, w, t.Name)
				src, reason := generate(block, t, &a, base, zero)
				if reason == "stage_deadline" && a.Dispatch == 0 {
					noBudget.Store(true)
					return
				}
				if reason != "" {
					a.Grade = grade{Status: reason, Total: len(t.Cases)}
				} else {
					check(os.WriteFile(base+".answer", []byte(src), 0600))
					a.Grade = run(t, src, lane, base)
				}
				a.End = time.Since(zero).Seconds()
				atomicRecord(base+".json", a)
				fmt.Println(string(encode(a)))
				// A single candidate may exhaust its cgroup. Never score a
				// generic infrastructure exit as a candidate failure. Retain the
				// unresolved row and require a passing same-lane reference
				// before assigning another request.
				unhealthy := false
				if a.Grade.Status == "infra" && block.Err() == nil {
					controls.Add(1)
					control := run(t, t.Ref, lane, base+".control")
					atomicRecord(base+".control", control)
					unhealthy = control.Status != "pass"
				}
				switch {
				case exceeds(a.Usage, a.Limit):
					abort("budget")
				case reason == "identity":
					abort("identity")
				case fatalCode(a.HTTP) || fatalCode(a.StreamError):
					abort("authorization")
				case unhealthy:
					abort("control")
				}
			}
		}()
	}
	wg.Wait()
	if ctx.Err() != nil || noBudget.Load() {
		abort("deadline")
	}
	r := terminal{Seed: seed, Width: w, Planned: len(tasks), Status: status, Drain: time.Since(zero).Seconds(), Controls: int(controls.Load())}
	atomicRecord(receiptName(root, seed, w), r)
	if status != "completed" {
		panic("stopped block, inspect private history")
	}
}

func fatalCode(code int) bool { return code == 401 || code == 402 || code == 403 }

func exceeds(u *usage, limit int) bool { return u != nil && u.Out > limit }
