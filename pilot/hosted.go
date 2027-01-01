package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const model = "qwen/qwen4-35b-a3b"
const canonical = model + "-20261203"
const api = "https://openrouter.ai/api/v1"

var client = &http.Client{Transport: &http.Transport{DisableCompression: true, MaxConnsPerHost: 4, MaxIdleConnsPerHost: 4}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }, Timeout: 270 * time.Second}

type usage struct {
	In      int      `json:"prompt_tokens"`
	Out     int      `json:"completion_tokens"`
	Cost    *float64 `json:"cost"`
	Details struct {
		Reasoning *int `json:"reasoning_tokens"`
	} `json:"completion_tokens_details"`
}
type attempt struct {
	Name, ID, Request, Version, Effort string
	Width, Seed, Lane, HTTP            int
	Dispatch, Service, End             float64
	First, Visible                     *float64
	Model, Provider                    bool
	Usage                              *usage
	Grade                              grade
}
type frame struct {
	Model, Provider string
	Error           json.RawMessage
	Choices         []struct {
		Index  int
		Delta  struct{ Content, Reasoning string }
		Finish string `json:"finish_reason"`
	}
	Usage *usage
}

func stream(body io.Reader, a *attempt, start time.Time) (string, string) {
	scan := bufio.NewScanner(body)
	scan.Buffer(make([]byte, 65536), 2<<20)
	var answer strings.Builder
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
			if !a.Provider || !a.Model {
				return "", "identity"
			}
			if finish == "length" {
				return "", "length"
			}
			if finish != "stop" || answer.Len() == 0 {
				return "", "protocol"
			}
			return answer.String(), ""
		}
		var f frame
		if json.Unmarshal([]byte(data), &f) != nil || len(f.Choices) > 1 || len(f.Error) > 0 && string(f.Error) != "null" {
			return "", "protocol"
		}
		if f.Provider != "" {
			if f.Provider != "Featherless" {
				return "", "identity"
			}
			a.Provider = true
		}
		if f.Model != "" {
			if f.Model != model && f.Model != canonical {
				return "", "identity"
			}
			a.Model = true
		}
		if len(f.Choices) == 1 {
			c := f.Choices[0]
			if c.Index != 0 || finish != "" && (c.Delta.Content != "" || c.Delta.Reasoning != "" || (c.Finish != "" && (c.Finish != finish || f.Usage == nil))) {
				return "", "protocol"
			}
			now := time.Since(start).Seconds()
			if c.Delta.Content != "" || c.Delta.Reasoning != "" {
				if a.First == nil {
					a.First = &now
				}
				a.Usage = nil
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
			a.Usage = f.Usage
		}
	}
	return "", "incomplete"
}
func payload(t task, seed int, effort string) []byte {
	limit := 12288
	if seed >= 201 {
		limit = 24576
	}
	return encode(map[string]any{"model": model, "messages": []map[string]string{{"role": "user", "content": t.Prompt}}, "stream": true, "max_tokens": limit, "temperature": 1.0, "top_p": 0.95, "top_k": 20, "seed": seed, "reasoning": map[string]string{"effort": effort}, "provider": map[string]any{"only": []string{"featherless/bf16"}, "quantizations": []string{"bf16"}, "allow_fallbacks": false, "require_parameters": true, "data_collection": "deny"}})
}
func generate(ctx context.Context, t task, a *attempt, base string, zero time.Time) (string, string) {
	data := payload(t, a.Seed, a.Effort)
	a.Request = digest(data)
	check(os.WriteFile(base+".request", data, 0600))
	req, e := http.NewRequestWithContext(ctx, "POST", api+"/chat/completions", bytes.NewReader(data))
	check(e)
	req.Header.Set("Authorization", "Bearer "+os.Getenv("OPENROUTER_API_KEY"))
	req.Header.Set("Content-Type", "application/json")
	file, e := os.OpenFile(base+".stream", os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	check(e)
	defer file.Close()
	start := time.Now()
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
	return stream(io.TeeReader(io.LimitReader(res.Body, 32<<20), file), a, start)
}
func hosted(mode string) {
	if os.Getenv("OPENROUTER_API_KEY") == "" || os.Getenv("PILOT_SOCKET") == "" {
		panic("use hosted.sh")
	}
	root := "../.local/v2/" + time.Now().UTC().Format("20060102T150405.000000Z") + "-" + mode
	check(os.Mkdir(root, 0700))
	fmt.Fprintln(os.Stderr, filepath.Base(root))
	tasks := make([]task, len(panel))
	for i, n := range panel {
		tasks[i] = load(n)
	}
	effort := "high"
	orders := [][]int{{1, 2, 4}, {2, 4, 1}, {4, 1, 2}}
	if mode == "low" {
		effort = "low"
		orders = [][]int{{4, 2, 1}}
	}
	if mode == "screen" {
		tasks = tasks[:4]
		orders = [][]int{{1}}
	}
	if mode == "smoke" {
		tasks = tasks[:1]
		orders = [][]int{{1}}
	}
	budget := 3 * time.Hour
	if mode != "core" && mode != "low" {
		budget = 20 * time.Minute
	}
	ctx, cancel := context.WithTimeout(context.Background(), budget)
	defer cancel()
	check(os.WriteFile(root+"/manifest", encode([]any{model, canonical, effort, orders, tasks, read("hosted.go")}), 0600))
	for j, widths := range orders {
		for _, w := range widths {
			seed := 201 + j
			if mode != "core" && mode != "low" {
				seed = 200
			}
			jobs := make(chan task, len(tasks))
			for _, t := range tasks {
				jobs <- t
			}
			close(jobs)
			var wg sync.WaitGroup
			block, stop := context.WithCancel(ctx)
			zero := time.Now()
			for lane := range w {
				wg.Add(1)
				go func() {
					defer wg.Done()
					for t := range jobs {
						if block.Err() != nil {
							return
						}
						a := attempt{Name: t.Name, ID: t.ID, Seed: seed, Width: w, Lane: lane, Effort: effort, Version: "hosted-direct-v2"}
						base := fmt.Sprintf("%s/%d-c%d-%s", root, seed, w, t.Name)
						src, reason := generate(block, t, &a, base, zero)
						if reason != "" {
							a.Grade = grade{Status: reason, Total: len(t.Cases)}
						} else {
							check(os.WriteFile(base+".answer", []byte(src), 0600))
							a.Grade = run(t, src, lane, base)
						}
						a.End = time.Since(zero).Seconds()
						check(os.WriteFile(base+".json", encode(a), 0600))
						fmt.Println(string(encode(a)))
						if reason == "identity" || a.HTTP == 401 || a.HTTP == 402 || a.HTTP == 403 || a.Grade.Status == "infra" {
							stop()
							return
						}
					}
				}()
			}
			wg.Wait()
			ended := block.Err() != nil
			stop()
			if ended {
				panic("stopped block, inspect private history")
			}
		}
	}
}
