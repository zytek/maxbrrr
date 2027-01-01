//go:build ignore

package main

import (
	"encoding/json"
	"os"
	"slices"
)

type timeline struct {
	Ticks, Width int64
	Spans        [][3]int64
}

func peak(q timeline) map[string]int64 {
	// Integrate load over the original timeline. Between adjacent boundaries
	// the integral is affine and can be evaluated by binary search.
	change := map[int64]int64{0: 0}
	for _, s := range q.Spans {
		change[s[0]] += s[2]
		change[s[1]] -= s[2]
	}
	var times []int64
	for t := range change {
		times = append(times, t)
	}
	slices.Sort(times)
	load, area := make([]int64, len(times)), make([]int64, len(times))
	starts := []int64{0, q.Ticks - q.Width + 1}
	for i, t := range times {
		if i > 0 {
			area[i] = area[i-1] + (t-times[i-1])*load[i-1]
			load[i] = load[i-1]
		}
		load[i] += change[t]
		for _, s := range []int64{t, t - q.Width} {
			if s > 0 && s <= q.Ticks-q.Width {
				starts = append(starts, s)
			}
		}
	}
	prefix := func(t int64) int64 {
		i, exact := slices.BinarySearch(times, t)
		if !exact {
			i--
		}
		return area[i] + (t-times[i])*load[i]
	}
	score := func(s int64) int64 { return prefix(s+q.Width) - prefix(s) }

	// The score is affine while neither window edge crosses a boundary.
	// Compare both ends of each disjoint integer interval, counting flat ties.
	slices.Sort(starts)
	starts = slices.Compact(starts)
	best, first, count := int64(-1<<62), int64(0), int64(0)
	for i, next := range starts[1:] {
		a, b := starts[i], next-1
		x, y := score(a), score(b)
		n := int64(1)
		if x == y {
			n = b - a + 1
		}
		if y > x {
			x, a = y, b
		}
		if x > best {
			best, first, count = x, a, 0
		}
		if x == best {
			count += n
		}
	}
	return map[string]int64{"score": best, "first": first, "count": count}
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	var q timeline
	for in.Decode(&q) == nil {
		out.Encode(peak(q))
	}
}
