package main

import (
	"bufio"
	"encoding/json"
	"os"
	"slices"
)

type request struct {
	Ticks int64
	Width int64
	Spans [][3]int64
}

type answer struct {
	Score int64 `json:"score"`
	First int64 `json:"first"`
	Count int64 `json:"count"`
}

func peak(r request) answer {
	last := r.Ticks - r.Width
	var score, slope int64
	events := map[int64]int64{0: 0}
	events[last] = 0
	for _, span := range r.Spans {
		a, b, v := span[0], span[1], span[2]
		score += max(0, min(b, r.Width)-a) * v
		// Moving s one step adds load(s+W) and subtracts load(s).
		// Clip earlier events to 0 and ignore slope beyond the final start.
		events[max(0, a-r.Width)] += v
		events[max(0, b-r.Width)] -= v
		events[min(last, a)] -= v
		events[min(last, b)] += v
	}
	keys := make([]int64, 0, len(events))
	for k := range events {
		keys = append(keys, k)
	}
	slices.Sort(keys)

	best := answer{score, 0, 1}
	for i, x := range keys[1:] {
		prev := keys[i]
		slope += events[prev]
		steps := x - prev
		// Visit (prev,x] exactly once, including all ties on flat segments.
		candidate := answer{score + slope, prev + 1, 1}
		score += slope * steps
		if slope > 0 {
			candidate = answer{score, x, 1}
		} else if slope == 0 {
			candidate.Count = steps
		}
		if candidate.Score > best.Score {
			best = candidate
		} else if candidate.Score == best.Score {
			best.Count += candidate.Count
		}
	}
	return best
}

func main() {
	in := json.NewDecoder(bufio.NewReader(os.Stdin))
	out := json.NewEncoder(os.Stdout)
	var req request
	for in.Decode(&req) == nil {
		if out.Encode(peak(req)) != nil {
			return
		}
	}
}
