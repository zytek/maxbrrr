// Package probes builds and scores direct streaming diagnostics. It neither
// dispatches requests nor executes any tool, even on a successful tool call.
package probes

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"strings"
	"time"
	"unicode/utf8"

	"maxbrrr/pilot/internal/routecheck"
)

const Version = "experimental-direct-probes-v2"
const function = "preview_bin"

type Plan struct {
	Kind string
	Seed int
}

func Plans() []Plan {
	var plans []Plan
	for _, kind := range []string{"speed", "tool"} {
		for seed := 198; seed <= 200; seed++ {
			plans = append(plans, Plan{Kind: kind, Seed: seed})
		}
	}
	return plans
}

func (p Plan) Body() []byte {
	type obj = map[string]any
	if (p.Kind != "speed" && p.Kind != "tool") || p.Seed < 198 || p.Seed > 200 {
		return nil
	}
	q := obj{
		"model": routecheck.Model, "stream": true, "seed": p.Seed,
		"temperature": 1.0, "top_p": 0.95, "top_k": 20,
		"provider": obj{"only": []string{routecheck.Tag}, "quantizations": []string{routecheck.Quantization},
			"require_parameters": true, "allow_fallbacks": false, "data_collection": "deny"},
	}
	prompt, effort, limit := "Count from 1 through 1000 in decimal, in order, separated by a single space. No other text.", "none", 512
	if p.Kind == "tool" {
		prompt = "Call preview_bin exactly once for bin B-17 with count 42 and urgent set to false. No other output."
		effort, limit = "low", 4096
		q["tool_choice"] = obj{"type": "function", "function": obj{"name": function}}
		q["tools"] = []obj{{"type": "function", "function": obj{
			"name": function, "description": "Preview a hypothetical bin allocation. No side effects.",
			"parameters": obj{
				"type": "object", "additionalProperties": false,
				"properties": obj{"bin": obj{"type": "string"}, "count": obj{"type": "integer"}, "urgent": obj{"type": "boolean"}},
				"required":   []string{"bin", "count", "urgent"},
			},
		}}}
	}
	q["messages"] = []obj{{"role": "user", "content": prompt}}
	q["max_tokens"], q["reasoning"] = limit, obj{"effort": effort}
	data, err := json.Marshal(q)
	if err != nil {
		panic(err)
	}
	return data
}

type Usage struct {
	In   *int     `json:"prompt_tokens"`
	Out  *int     `json:"completion_tokens"`
	Cost *float64 `json:"cost"`
}

// Durations in seconds start immediately before HTTP dispatch. First is the
// first content or reasoning delta, Visible is the first content delta, Tool
// is the first tool delta. TokensPerSecond uses reported completion tokens
// over the full service interval including queueing, prefill and transport.
// It can include reasoning and is not an aligned decode measurement.
type Result struct {
	Outcome                 string
	StreamError             int
	Model, Provider, Capped bool
	First, Visible, Tool    *float64
	Service                 float64
	Usage                   *Usage
	TokensPerSecond         *float64
}

type call struct {
	Index    *int
	ID, Type string
	Function struct{ Name, Arguments string }
}

type frame struct {
	Model, Provider string
	Error           *struct{ Code int }
	Usage           *json.RawMessage
	Choices         []struct {
		Index  *int
		Finish string `json:"finish_reason"`
		Delta  struct {
			Content, Reasoning, Refusal string
			Tools                       []call          `json:"tool_calls"`
			Legacy                      json.RawMessage `json:"function_call"`
		}
	}
}

// Reject duplicate object keys (including escaped aliases) before decoding
// typed fields. Go's normal JSON unmarshaler silently accepts the last value.
func unique(data []byte) bool {
	if !utf8.Valid(data) || !json.Valid(data) {
		return false
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.UseNumber()
	var next func(int) bool
	next = func(depth int) bool {
		if depth > 32 {
			return false
		}
		token, err := d.Token()
		if err != nil {
			return false
		}
		if token != json.Delim('{') && token != json.Delim('[') {
			return true
		}
		var keys map[string]bool
		if token == json.Delim('{') {
			keys = make(map[string]bool)
		}
		for d.More() {
			if keys != nil {
				key, err := d.Token()
				if err != nil || keys[key.(string)] {
					return false
				}
				keys[key.(string)] = true
			}
			if !next(depth + 1) {
				return false
			}
		}
		_, err = d.Token()
		return err == nil
	}
	return next(0)
}

func exactArgs(data []byte) bool {
	var args map[string]json.RawMessage
	if !unique(data) || json.Unmarshal(data, &args) != nil || len(args) != 3 {
		return false
	}
	var bin string
	return json.Unmarshal(args["bin"], &bin) == nil && bin == "B-17" &&
		string(args["count"]) == "42" && string(args["urgent"]) == "false"
}

// Read expects one OpenRouter data line per event. It never echoes remote
// strings. Service ends at the terminal marker or first unrecoverable fault.
func (p Plan) Read(body io.Reader, start time.Time) (r Result) {
	r.Outcome = "protocol"
	defer func() {
		r.Service = time.Since(start).Seconds()
		if r.Outcome == "pass" && r.Usage != nil && r.Usage.Out != nil && *r.Usage.Out > 0 && r.Service > 0 {
			rate := float64(*r.Usage.Out) / r.Service
			r.TokensPerSecond = &rate
		}
	}()
	if p.Kind != "speed" && p.Kind != "tool" {
		return
	}
	s := bufio.NewScanner(io.LimitReader(body, 32<<20))
	s.Buffer(make([]byte, 65536), 2<<20)
	var args, name strings.Builder
	var tracker UsageTracker
	var latest *Counters
	var haveID, haveType, visible bool
	var finish string
	for s.Scan() {
		line := s.Bytes()
		if len(line) == 0 || line[0] == ':' {
			continue
		}
		data, ok := bytes.CutPrefix(line, []byte("data:"))
		if !ok {
			return
		}
		data = bytes.TrimSpace(data)
		if bytes.Equal(data, []byte("[DONE]")) {
			if latest != nil {
				r.Usage = &Usage{In: &latest.In, Out: &latest.Out, Cost: latest.Cost}
			}
			switch {
			case !r.Model || !r.Provider:
				r.Outcome = "identity"
			case p.Kind == "speed" && visible && (finish == "length" || finish == "stop"):
				r.Outcome = "pass"
			case p.Kind == "tool" && finish == "length":
				r.Outcome = "length"
			case p.Kind == "tool" && finish == "tool_calls" && !visible && haveID && haveType && name.String() == function && exactArgs([]byte(args.String())):
				r.Outcome = "pass"
			}
			return
		}
		var f frame
		if !unique(data) || len(data) == 0 || data[0] != '{' || json.Unmarshal(data, &f) != nil || len(f.Choices) > 1 {
			return
		}
		if f.Model != "" {
			if f.Model != routecheck.Model && f.Model != routecheck.Canonical {
				r.Outcome = "identity"
				return
			}
			r.Model = true
		}
		if f.Provider != "" {
			if f.Provider != routecheck.Provider {
				r.Outcome = "identity"
				return
			}
			r.Provider = true
		}
		if f.Error != nil {
			if f.Error.Code >= 400 && f.Error.Code <= 599 {
				r.StreamError = f.Error.Code
				r.Outcome = "provider_error"
			}
			return
		}
		if len(f.Choices) == 1 {
			c := f.Choices[0]
			d := c.Delta
			if c.Index == nil || *c.Index != 0 || d.Refusal != "" || len(d.Legacy) > 0 && string(d.Legacy) != "null" {
				return
			}
			if finish != "" && (d.Content != "" || d.Reasoning != "" || len(d.Tools) > 0 || (c.Finish != "" && (c.Finish != finish || f.Usage == nil))) {
				return
			}
			now := time.Since(start).Seconds()
			if d.Content != "" || d.Reasoning != "" || len(d.Tools) > 0 {
				latest = nil
			}
			if (d.Content != "" || d.Reasoning != "") && r.First == nil {
				r.First = &now
			}
			if d.Content != "" {
				if r.Visible == nil {
					r.Visible = &now
				}
				visible = visible || strings.TrimSpace(d.Content) != ""
			}
			if len(d.Tools) > 0 {
				if p.Kind != "tool" || len(d.Tools) != 1 {
					return
				}
				t := d.Tools[0]
				if t.Index == nil || *t.Index != 0 || (t.ID != "" && (haveID || strings.TrimSpace(t.ID) == "")) || (t.Type != "" && t.Type != "function") {
					return
				}
				if r.Tool == nil {
					r.Tool = &now
				}
				haveID = haveID || t.ID != ""
				haveType = haveType || t.Type == "function"
				name.WriteString(t.Function.Name)
				args.WriteString(t.Function.Arguments)
				if name.Len() > len(function) || args.Len() > 65536 {
					return
				}
			}
			if c.Finish != "" {
				finish = c.Finish
				r.Capped = finish == "length"
			}
		}
		if f.Usage != nil {
			latest = tracker.Observe(*f.Usage)
		}
	}
	r.Outcome = "incomplete"
	return
}
