package main

import (
	"encoding/json"
	"os"
	"slices"
)

type shipment struct {
	Capacity int
	Sizes    []int
}

func pack(s shipment) [][]int {
	order := make([]int, len(s.Sizes))
	for i := range order {
		order[i] = i
	}
	slices.SortStableFunc(order, func(a, b int) int { return s.Sizes[b] - s.Sizes[a] })
	var best [][]int
	boxes := make([][]int, len(order))
	loads := make([]int, len(order))
	var search func(int, int)
	search = func(pos, used int) {
		if best != nil && used >= len(best) {
			return
		}
		if pos == len(order) {
			best = make([][]int, used)
			for b := range best {
				best[b] = slices.Clone(boxes[b])
			}
			return
		}
		item := order[pos]
		size := s.Sizes[item]
		// Equal loads are interchangeable for all remaining decisions.
		var tried [101]bool
		for b := 0; b < used; b++ {
			if tried[loads[b]] || loads[b]+size > s.Capacity {
				continue
			}
			tried[loads[b]] = true
			boxes[b] = append(boxes[b], item)
			loads[b] += size
			search(pos+1, used)
			loads[b] -= size
			boxes[b] = boxes[b][:len(boxes[b])-1]
		}
		boxes[used] = []int{item}
		loads[used] = size
		search(pos+1, used+1)
	}
	search(0, 0)
	return best
}

func main() {
	dec, enc := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var s shipment
		if dec.Decode(&s) != nil {
			return
		}
		if enc.Encode(pack(s)) != nil {
			return
		}
	}
}
