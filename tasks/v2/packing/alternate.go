//go:build ignore

package main

import (
	"encoding/json"
	"os"
)

type state struct{ count, used, last int }

// Order items into consecutive boxes. For each subset minimize box count,
// then occupied space in the final box. A lighter last box can accept every
// continuation the heavier one can.
func boxes(sizes []int, capacity int) [][]int {
	full := (1 << len(sizes)) - 1
	dp := make([]state, full+1)
	for mask := 1; mask <= full; mask++ {
		best := state{count: len(sizes) + 1}
		for i, size := range sizes {
			bit := 1 << i
			if mask&bit == 0 {
				continue
			}
			s := dp[mask^bit]
			if s.count == 0 || s.used+size > capacity {
				s.count++
				s.used = 0
			}
			s.used += size
			s.last = i
			if s.count < best.count || s.count == best.count && s.used < best.used {
				best = s
			}
		}
		dp[mask] = best
	}
	answer := make([][]int, dp[full].count)
	for mask := full; mask != 0; {
		s := dp[mask]
		answer[s.count-1] = append(answer[s.count-1], s.last)
		mask ^= 1 << s.last
	}
	return answer
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	var q struct {
		Sizes    []int
		Capacity int
	}
	for in.Decode(&q) == nil {
		out.Encode(boxes(q.Sizes, q.Capacity))
	}
}
