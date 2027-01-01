package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
)

// Each live deployment is reached through its own operator-managed localhost
// port. No cloud credentials, proxy, redirects or model management calls.
type deployment struct {
	URL, Model, Engine, Build, Weights, Recipe, Launch string
	Context                                            int
	Dry                                                *float64
	EffortField                                        string
}
type pairConfig struct {
	Sides  []deployment
	Effort string
}

var safeLabel = regexp.MustCompile(`^[a-zA-Z0-9][a-zA-Z0-9_.:/+-]{0,159}$`)

func (c pairConfig) validate() {
	if len(c.Sides) != 2 || !slices.Contains([]string{"low", "high", "xhigh"}, c.Effort) {
		panic("two deployments and one common effort required")
	}
	for _, p := range c.Sides {
		u, e := url.Parse(p.URL)
		if e != nil || u.Scheme != "http" || u.Hostname() != "127.0.0.1" || u.Port() == "" || u.User != nil || p.URL != "http://"+u.Host+"/v1" {
			panic("expected a dedicated loopback /v1 endpoint")
		}
		port, err := strconv.Atoi(u.Port())
		if err != nil || port < 1 || port > 65535 || strconv.Itoa(port) != u.Port() {
			panic("noncanonical loopback port")
		}
		for _, s := range []string{p.Model, p.Engine, p.Build, p.Weights, p.Recipe, p.Launch} {
			if !safeLabel.MatchString(s) {
				panic("missing deployment identity")
			}
		}
		if p.Context <= 0 || p.Context > 1<<30 || !slices.Contains([]string{"template", "reasoning_effort"}, p.EffortField) {
			panic("unknown limits or unsupported effort mapping")
		}
		if strings.EqualFold(p.Engine, "infernix") && (p.Dry == nil || *p.Dry != 0) {
			panic("confirm DRY zero from the launch recipe")
		}
	}
	a, b := c.Sides[0], c.Sides[1]
	if a.URL == b.URL || a.Launch == b.Launch {
		panic("expected distinct deployments")
	}
}

type localEndpoint struct {
	deployment
	http *http.Client
}

func connectLocal(ctx context.Context, p deployment) localEndpoint {
	e := localEndpoint{p, &http.Client{Transport: &http.Transport{DisableCompression: true, MaxConnsPerHost: 4, MaxIdleConnsPerHost: 4}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, "GET", p.URL+"/models", nil)
	check(err)
	res, err := e.http.Do(req)
	check(err)
	defer res.Body.Close()
	var ids struct {
		Data []struct {
			ID  string
			Max int `json:"max_model_len"`
		}
	}
	data, err := io.ReadAll(io.LimitReader(res.Body, 1<<20))
	check(err)
	check(json.Unmarshal(data, &ids))
	for _, id := range ids.Data {
		if res.StatusCode == 200 && id.ID == p.Model && (id.Max == 0 || id.Max >= p.Context) {
			return e
		}
	}
	panic("endpoint identity or context unavailable")
}

func localPayload(p deployment, t task, seed int, d design) []byte {
	var obj map[string]any
	check(json.Unmarshal(payload(t, seed, d.Effort, d.Limit), &obj))
	delete(obj, "provider")
	delete(obj, "reasoning")
	obj["model"] = p.Model
	obj["stream_options"] = map[string]bool{"include_usage": true}
	if p.EffortField == "template" {
		obj["chat_template_kwargs"] = map[string]any{"enable_thinking": true, "reasoning_effort": d.Effort}
	} else {
		obj["reasoning_effort"] = d.Effort
	}
	return encode(obj)
}
func (e localEndpoint) generate(ctx context.Context, data []byte, base string, zero time.Time, cap time.Duration, a *attempt) (string, string) {
	if len(data)+a.Limit+1024 > e.Context {
		return "", "capacity"
	}
	req, err := http.NewRequestWithContext(ctx, "POST", e.URL+"/chat/completions", bytes.NewReader(data))
	check(err)
	req.Header.Set("Content-Type", "application/json")
	file, err := os.OpenFile(base+".stream", os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	check(err)
	defer file.Close()
	start := time.Now()
	if !fullOpportunity(ctx, start, cap) {
		return "", "stage_deadline"
	}
	call, cancel := context.WithDeadline(ctx, start.Add(cap))
	defer cancel()
	a.Dispatch = start.Sub(zero).Seconds()
	defer func() { a.Service = time.Since(start).Seconds() }()
	res, err := e.http.Do(req.WithContext(call))
	if err != nil {
		return "", interruption(ctx, call, "transport")
	}
	defer res.Body.Close()
	a.HTTP = res.StatusCode
	if res.StatusCode != 200 {
		_, _ = io.Copy(file, io.LimitReader(res.Body, 65536))
		return "", "http"
	}
	src, status := streamFor(io.TeeReader(io.LimitReader(res.Body, 32<<20), file), a, start, e.Model)
	return src, interruption(ctx, call, status)
}

// Simulated endpoints use the identical HTTP transport, scheduler, task
// order and isolated graders. Only the server knows the reference source.
func localFixture(side int, tasks []task) (deployment, func()) {
	lookup := map[string]string{}
	for _, t := range tasks {
		lookup[t.Prompt] = t.Ref
	}
	id := fmt.Sprintf("fixture-%d", side)
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/v1/models" {
			fmt.Fprintf(w, `{"data":[{"id":"%s"}]}`, id)
			return
		}
		var q struct{ Messages []struct{ Content string } }
		if r.URL.Path != "/v1/chat/completions" || json.NewDecoder(r.Body).Decode(&q) != nil || len(q.Messages) == 0 {
			w.WriteHeader(400)
			return
		}
		source, ok := lookup[q.Messages[0].Content]
		if !ok {
			w.WriteHeader(400)
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprintf(w, "data: %s\n\n", encode(map[string]any{"model": id, "choices": []any{}}))
		w.(http.Flusher).Flush()
		time.Sleep(time.Duration(220+50*side+len(source)%90) * time.Millisecond)
		fmt.Fprintf(w, "data: %s\n\ndata: [DONE]\n\n", encode(map[string]any{"model": id, "choices": []any{map[string]any{"index": 0, "delta": map[string]string{"content": source}, "finish_reason": "stop"}}}))
	}))
	return deployment{URL: s.URL + "/v1", Model: id, Engine: "fixture", Build: "local-v1", Weights: "fixture", Recipe: "reference", Launch: id, Context: 131072, EffortField: "template"}, s.Close
}
