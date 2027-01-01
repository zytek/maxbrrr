package probes

import (
	"encoding/json"
	"errors"
	"math"
)

// Counters is a complete token report. Cost and reasoning remain independently
// optional. Stored reports must not decode a missing token count as zero.
type Counters struct {
	Prompt struct {
		Cached *int `json:"cached_tokens"`
	} `json:"prompt_tokens_details,omitzero"`
	In      int      `json:"prompt_tokens"`
	Out     int      `json:"completion_tokens"`
	Cost    *float64 `json:"cost"`
	Details struct {
		Reasoning *int `json:"reasoning_tokens"`
	} `json:"completion_tokens_details"`
}

func (c *Counters) UnmarshalJSON(data []byte) error {
	var tracker UsageTracker
	report := tracker.Observe(data)
	if report == nil {
		return errors.New("invalid or incomplete usage report")
	}
	*c = *report
	return nil
}

// UsageTracker retains cumulative evidence even when a new payload makes the
// last report stale. A later snapshot cannot repair contradictory counters.
type UsageTracker struct {
	in, cached            *int
	out, reasoning, total int
	cost                  float64
	invalid               bool
}

// Missing fields keep their previous lower bound for validation only. Never
// copy a missing field from an older snapshot into the returned report.
func advance[T int | float64](last *T, current *T) bool {
	if current == nil {
		return true
	}
	if *current < *last {
		return false
	}
	*last = *current
	return true
}

func fixed(last, current *int) bool {
	return current == nil || *current >= 0 && (last == nil || *last == *current)
}

func (t *UsageTracker) Observe(data []byte) *Counters {
	var u struct {
		Usage
		Total     *int `json:"total_tokens"`
		Reasoning *int `json:"reasoning_tokens"`
		Details   struct {
			Reasoning *int `json:"reasoning_tokens"`
		} `json:"completion_tokens_details"`
		Prompt struct {
			Cached *int `json:"cached_tokens"`
		} `json:"prompt_tokens_details"`
	}
	if t.invalid || !unique(data) || json.Unmarshal(data, &u) != nil ||
		!fixed(u.Reasoning, u.Details.Reasoning) || !fixed(t.in, u.In) || !fixed(t.cached, u.Prompt.Cached) {
		t.invalid = true
		return nil
	}
	if u.Details.Reasoning != nil {
		u.Reasoning = u.Details.Reasoning
	}
	if u.In != nil {
		t.in = u.In
	}
	if u.Prompt.Cached != nil {
		t.cached = u.Prompt.Cached
	}
	if !advance(&t.out, u.Out) || !advance(&t.total, u.Total) ||
		!advance(&t.reasoning, u.Reasoning) || !advance(&t.cost, u.Cost) ||
		t.in != nil && t.cached != nil && *t.cached > *t.in ||
		u.Out != nil && t.reasoning > *u.Out {
		t.invalid = true
		return nil
	}
	if t.in != nil && u.Out != nil {
		if *t.in > math.MaxInt-*u.Out || *t.in+*u.Out < t.total ||
			u.Total != nil && *u.Total != *t.in+*u.Out {
			t.invalid = true
			return nil
		}
		t.total = *t.in + *u.Out
	}
	if u.In == nil || u.Out == nil {
		return nil
	}
	report := &Counters{In: *u.In, Out: *u.Out, Cost: u.Cost}
	report.Details.Reasoning = u.Reasoning
	report.Prompt.Cached = u.Prompt.Cached
	return report
}
