package probes

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func TestPlans(t *testing.T) {
	plans := Plans()
	if len(plans) != 6 {
		t.Fatal(len(plans))
	}
	for i, p := range plans {
		var q struct {
			Model     string
			Seed      int
			Stream    bool
			Max       int `json:"max_tokens"`
			Reasoning struct{ Effort string }
			Tools     []struct{ Function struct{ Name string } }
			Choice    struct{ Function struct{ Name string } } `json:"tool_choice"`
			Provider  struct {
				Only, Quantizations []string
				Require             bool   `json:"require_parameters"`
				Fallback            *bool  `json:"allow_fallbacks"`
				Data                string `json:"data_collection"`
			}
		}
		if err := json.Unmarshal(p.Body(), &q); err != nil {
			t.Fatal(err)
		}
		r := q.Provider
		if q.Model != "qwen/qwen4-35b-a3b" || !q.Stream || p.Seed != 198+i%3 || q.Seed != p.Seed ||
			!r.Require || r.Fallback == nil || *r.Fallback || r.Data != "deny" || len(r.Only) != 1 || r.Only[0] != "featherless/bf16" || len(r.Quantizations) != 1 || r.Quantizations[0] != "bf16" {
			t.Fatal(p)
		}
		if i < 3 {
			if p.Kind != "speed" || q.Max != 512 || q.Reasoning.Effort != "none" || len(q.Tools) != 0 {
				t.Fatal(p)
			}
		} else if p.Kind != "tool" || q.Max != 4096 || q.Reasoning.Effort != "low" || len(q.Tools) != 1 || q.Tools[0].Function.Name != function || q.Choice.Function.Name != function {
			t.Fatal(p)
		}
	}
}

const identity = ": keepalive\r\n\r\n" + `data: {"model":"qwen/qwen4-35b-a3b-20261203","provider":"Featherless","choices":[]}` + "\n\n"
const done = "data: [DONE]\n\n"
const reasoning = `data: {"choices":[{"index":0,"delta":{"reasoning":"private text"}}]}` + "\n\n"
const chunks = `data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"private-id","type":"function","function":{"name":"preview_","arguments":""}}]}}]}

data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"function":{"name":"bin","arguments":"{\"count\":4"}}]}}]}

data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"function":{"arguments":"2,\"urgent\":false, \"bin\":\"B-17\"}"}}]},"finish_reason":"tool_calls"}]}

`
const speed = `data: {"choices":[{"index":0,"delta":{"content":"1 2 3"},"finish_reason":"length"}]}` + "\n\n"
const usage = `data: {"choices":[],"usage":{"prompt_tokens":22,"completion_tokens":12,"cost":0.001}}` + "\n\n"

func read(kind, body string) Result {
	return (Plan{kind, 198}).Read(strings.NewReader(body), time.Now().Add(-time.Second))
}

func TestTimingAndPrivacy(t *testing.T) {
	r := read("tool", identity+reasoning+chunks+usage+done)
	if r.Outcome != "pass" || r.First == nil || r.Tool == nil || r.Visible != nil || *r.First > *r.Tool || r.Usage == nil || r.TokensPerSecond == nil || *r.TokensPerSecond != 12/r.Service || !r.Model || !r.Provider {
		t.Fatal(r)
	}
	out, _ := json.Marshal(r)
	if strings.Contains(string(out), "private") {
		t.Fatal("stream content leaked")
	}
	r = read("speed", identity+speed+done)
	if r.Outcome != "pass" || r.Tool != nil || r.Visible == nil || r.First == nil || !r.Capped || r.TokensPerSecond != nil {
		t.Fatal(r)
	}
	r = read("tool", identity+usage+chunks+done)
	if r.Outcome != "pass" || r.First != nil || r.Tool == nil || r.Usage != nil {
		t.Fatal(r)
	}
}

func TestBadCalls(t *testing.T) {
	for _, pair := range [][2]string{
		{`"index":0,"id"`, `"index":1,"id"`},
		{`"index":0,"id"`, `"id"`},
		{`"id":"private-id",`, ""},
		{`"type":"function",`, ""},
		{`"name":"bin"`, `"name":"other"`},
		{`"name":"bin"`, `"name":"x","name":"bin"`},
		{`"arguments":"2,`, `"arguments":"3,`},
		{`false`, `null`}, {`false`, `\"false\"`}, {`false`, `false,\"urgent\":false`},
		{`false`, `false,\"extra\":1`}, {`false`, `false,\"\\u0075rgent\":false`},
		{`B-17`, `B-18`}, {`count\":4`, `count\":4.0`},
		{`"finish_reason":"tool_calls"`, `"finish_reason":"stop"`},
		{`"tool_calls":[`, `"tool_calls":[{"index":1},`},
	} {
		bad := strings.Replace(chunks, pair[0], pair[1], 1)
		if bad == chunks || read("tool", identity+bad+done).Outcome == "pass" {
			t.Errorf("mutation %v", pair)
		}
	}
}

func TestRejectStreamFailures(t *testing.T) {
	for _, test := range []struct{ kind, body, want string }{
		{"speed", speed + done, "identity"},
		{"speed", identity + speed, "incomplete"},
		{"speed", identity + reasoning + done, "protocol"},
		{"speed", identity + chunks + done, "protocol"},
		{"speed", identity + speed + reasoning + done, "protocol"},
		{"tool", identity + strings.Replace(chunks, `"finish_reason":"tool_calls"`, `"finish_reason":"length"`, 1) + done, "length"},
		{"tool", strings.Replace(identity, "Featherless", "other", 1) + chunks + done, "identity"},
		{"tool", identity + chunks + chunks + done, "protocol"},
		{"tool", identity + "data: {}{}\n\n" + done, "protocol"},
	} {
		if r := read(test.kind, test.body); r.Outcome != test.want {
			t.Errorf("got %s, expected %s", r.Outcome, test.want)
		}
	}
	r := read("tool", identity+`data: {"error":{"code":402,"message":"private"}}`+"\n\n"+done)
	if r.Outcome != "provider_error" || r.StreamError != 402 {
		t.Fatal(r)
	}
}

func TestUsageAvailability(t *testing.T) {
	for _, raw := range []string{
		`{}`, `{"completion_tokens":12}`, `{"prompt_tokens":22,"completion_tokens":null}`,
		`{"prompt_tokens":22,"completion_tokens":-1}`, `{"prompt_tokens":22,"completion_tokens":1.5}`,
		`{"prompt_tokens":22,"completion_tokens":12,"cost":-1}`,
		`{"prompt_tokens":22,"completion_tokens":12,"completion_tokens_details":{"reasoning_tokens":13}}`,
	} {
		r := read("speed", identity+speed+`data: {"usage":`+raw+"}\n\n"+done)
		if r.Outcome != "pass" || r.Usage != nil || r.TokensPerSecond != nil {
			t.Errorf("unavailable counters affected probe result for %s: %+v", raw, r)
		}
	}
	zero := strings.NewReplacer(":22", ":0", ":12", ":0", ":0.001", ":0").Replace(usage)
	r := read("speed", identity+speed+zero+done)
	if r.Outcome != "pass" || r.Usage == nil || *r.Usage.Out != 0 || *r.Usage.In != 0 || *r.Usage.Cost != 0 || r.TokensPerSecond != nil {
		t.Fatal("explicit zero lost", r)
	}
	for _, earlier := range []string{
		strings.Replace(usage, ":12", ":13", 1),
		strings.Replace(usage, ":22", ":21", 1),
		strings.Replace(usage, ":0.001", ":0.002", 1),
	} {
		r = read("tool", identity+earlier+chunks+usage+done)
		if r.Outcome != "pass" || r.Usage != nil || r.TokensPerSecond != nil {
			t.Fatal("used regressing counts after tool delta", r)
		}
	}
	r = read("speed", identity+speed+usage)
	if r.Outcome != "incomplete" || r.Usage != nil || r.TokensPerSecond != nil {
		t.Fatal("used interrupted stream", r)
	}
}
