package main

import (
	"context"
	"encoding/json"
	"net/http"
	"os"
	"reflect"
	"strings"
	"testing"
	"time"

	"maxbrrr/pilot/internal/routecheck"
)

func TestHostedUsage(t *testing.T) {
	const content = `data: {"model":"qwen/qwen4-35b-a3b","provider":"Featherless","choices":[{"index":0,"delta":{"content":"ok"},"finish_reason":"stop"}]}` + "\n\n"
	const done = "data: [DONE]\n\n"
	event := func(raw string) string { return `data: {"usage":` + raw + "}\n\n" }
	const good = `{"prompt_tokens":4,"completion_tokens":3,"cost":0.1,"completion_tokens_details":{"reasoning_tokens":2}}`
	const zero = `{"prompt_tokens":0,"completion_tokens":0,"cost":0,"completion_tokens_details":{"reasoning_tokens":0}}`
	read := func(body string) *usage {
		t.Helper()
		var a attempt
		if answer, reason := stream(strings.NewReader(body+done), &a, time.Now()); reason != "" || answer != "ok" {
			t.Fatalf("accounting changed answer or outcome: %q, %q", answer, reason)
		}
		return a.Usage
	}
	for _, raw := range []string{
		`{}`, `null`, `false`, `{"prompt_tokens":4}`, `{"completion_tokens":3}`,
		`{"prompt_tokens":null,"completion_tokens":3}`, `{"prompt_tokens":4,"completion_tokens":null}`,
		`{"prompt_tokens":-1,"completion_tokens":3}`, `{"prompt_tokens":4,"completion_tokens":-1}`,
		`{"prompt_tokens":4,"completion_tokens":1.5}`, `{"prompt_tokens":"4","completion_tokens":3}`,
		`{"prompt_tokens":4,"completion_tokens":3,"cost":-0.1}`, `{"prompt_tokens":4,"completion_tokens":3,"cost":1e999}`,
		`{"prompt_tokens":4,"completion_tokens":3,"total_tokens":6}`,
		`{"prompt_tokens":4,"completion_tokens":3,"prompt_tokens_details":{"cached_tokens":5}}`,
		`{"prompt_tokens":4,"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":4}}`,
		`{"prompt_tokens":4,"completion_tokens":3,"completion_tokens_details":{"reasoning_tokens":-1}}`,
		`{"prompt_tokens":4,"completion_tokens":3,"reasoning_tokens":1,"completion_tokens_details":{"reasoning_tokens":0}}`,
		`{"prompt_tokens":4,"completion_tokens":9223372036854775807}`,
		`{"prompt_tokens":4,"completion_tokens":9223372036854775808}`,
		`{"prompt_tokens":4,"completion_tokens":-1,"completion_tokens":3}`,
	} {
		if read(content+event(raw)) != nil {
			t.Errorf("accepted %s", raw)
		}
		var stored usage
		if json.Unmarshal([]byte(raw), &stored) == nil {
			t.Errorf("accepted invalid stored counters %s", raw)
		}
	}
	for _, raw := range []string{good, zero} {
		u := read(content + event(raw))
		var stored usage
		if u == nil || u.Cost == nil || u.Details.Reasoning == nil ||
			json.Unmarshal([]byte(raw), &stored) != nil || !reflect.DeepEqual(*u, stored) {
			t.Fatal("lost complete counters", raw)
		}
	}
	if u := read(content + event(zero)); u.In != 0 || u.Out != 0 || *u.Cost != 0 || *u.Details.Reasoning != 0 {
		t.Fatal("changed explicit zero")
	}
	if read(event(good)+content) != nil || read(content+event(good)+event(`{"prompt_tokens":4}`)) != nil {
		t.Fatal("retained stale counts")
	}
	if u := read(event(good) + content + event(`{"prompt_tokens":4,"completion_tokens":5}`)); u == nil || u.In != 4 || u.Out != 5 || u.Cost != nil || u.Details.Reasoning != nil {
		t.Fatal("merged snapshots or lost updated report")
	}
	for _, raw := range []string{
		`{"prompt_tokens":5,"completion_tokens":4}`, `{"prompt_tokens":3,"completion_tokens":4}`,
		`{"prompt_tokens":4,"completion_tokens":2}`, `{"prompt_tokens":4,"completion_tokens":3,"cost":0.09}`,
		`{"prompt_tokens":4,"completion_tokens":3,"reasoning_tokens":1}`,
	} {
		if read(event(good)+content+event(raw)+event(good)) != nil {
			t.Errorf("accepted inconsistent snapshots %s", raw)
		}
	}
	var a attempt
	if _, status := stream(strings.NewReader(content+event(good)), &a, time.Now()); status != "incomplete" || a.Usage != nil {
		t.Fatal("used provisional counts after interrupted stream")
	}
}

func TestHostedRequestAdmission(t *testing.T) {
	previous := client
	mock := &observeDeadline{}
	client = &http.Client{Transport: mock}
	defer func() { client = previous }()
	ctx := context.WithValue(t.Context(), windowKey{}, routecheck.Window(27000))
	plan := schedule("standard")
	small := task{Name: "small", Prompt: "short"}
	large := task{Name: "large", Prompt: "short", Prior: strings.Repeat("ö", 850)}
	if requestWindow(ctx).Validate(payload(small, 301, plan.Effort, plan.Limit)) != nil {
		t.Fatal("ordinary request rejected")
	}
	for _, tc := range []struct {
		name string
		ctx  context.Context
		task task
	}{
		{"missing admission", t.Context(), small},
		{"revision exceeds context", ctx, large},
		{"prompt exceeds context", ctx, task{Name: "large", Prompt: strings.Repeat("x", 3000)}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			defer func() {
				if recover() == nil {
					t.Fatal("expected blocked dispatch")
				}
				files, err := os.ReadDir(root)
				if err != nil || len(files) != 0 || !mock.deadline.IsZero() {
					t.Fatal("rejected dispatch created request evidence or reached transport", files, err)
				}
			}()
			runBlock(tc.ctx, root, []task{small, tc.task}, 301, 1, plan)
		})
	}
}
