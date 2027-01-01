package main

import (
	"encoding/json"
	"math/bits"
)

// Inputs come from trusted fixtures. A pointer for each submitted item
// distinguishes JSON null from item zero. No ordering is imposed.
func packingOK(input, output []byte) bool {
	var s struct {
		Capacity int
		Sizes    []int
	}
	var boxes [][]*int
	if json.Unmarshal(input, &s) != nil || len(s.Sizes) > 12 || s.Capacity < 1 || s.Capacity > 100 {
		return false
	}
	for _, size := range s.Sizes {
		if size < 1 || size > s.Capacity {
			return false
		}
	}
	if json.Unmarshal(output, &boxes) != nil || boxes == nil || len(boxes) > len(s.Sizes) {
		return false
	}
	seen := 0
	for _, box := range boxes {
		if len(box) == 0 {
			return false
		}
		load := 0
		for _, p := range box {
			if p == nil || *p < 0 || *p >= len(s.Sizes) || seen&(1<<*p) != 0 {
				return false
			}
			seen |= 1 << *p
			load += s.Sizes[*p]
		}
		if load > s.Capacity {
			return false
		}
	}
	full := (1 << len(s.Sizes)) - 1
	if seen != full {
		return false
	}
	// Independent subset DP. In any partition the lowest-index item belongs
	// to one box. Exhaust all choices for its companions, solving the rest
	// using only earlier (smaller) masks. At most (3^12 - 1)/2 candidates.
	weight, cost := make([]int, full+1), make([]int, full+1)
	for mask := 1; mask <= full; mask++ {
		anchor := mask & -mask
		rest := mask ^ anchor
		weight[mask] = weight[rest] + s.Sizes[bits.TrailingZeros(uint(anchor))]
		cost[mask] = 1 + cost[rest]
		if weight[mask] <= s.Capacity {
			cost[mask] = 1
			continue
		}
		for sub := rest; sub != 0; sub = (sub - 1) & rest {
			if weight[sub|anchor] <= s.Capacity {
				cost[mask] = min(cost[mask], 1+cost[rest^sub])
			}
		}
	}
	return len(boxes) == cost[full]
}
