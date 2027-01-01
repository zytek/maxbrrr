package main

import (
	"encoding/json"
	"os"
)

type deployment struct {
	Capacity    [2]int
	Jobs, Edges [][2]int
}

func plan(d deployment) [][]int {
	n := len(d.Jobs)
	parents := make([][]int, n)
	for _, edge := range d.Edges {
		parents[edge[1]] = append(parents[edge[1]], edge[0])
	}
	var order []int
	seen := make([]bool, n)
	var visit func(int)
	visit = func(j int) {
		if seen[j] {
			return
		}
		seen[j] = true
		for _, p := range parents[j] {
			visit(p)
		}
		order = append(order, j)
	}
	for j := range d.Jobs {
		visit(j)
	}

	// In this fixed topological order every predecessor already has a
	// slot. Keep gaps available for unrelated jobs assigned later.
	load := make([][2]int, n)
	slot := make([]int, n)
	var best [][]int
	var search func(int, int)
	search = func(i, end int) {
		if best != nil && end >= len(best) {
			return
		}
		if i == n {
			best = make([][]int, end)
			for j, r := range slot {
				best[r] = append(best[r], j)
			}
			return
		}
		j := order[i]
		start := 0
		for _, p := range parents[j] {
			start = max(start, slot[p]+1)
		}
		cpu, mem := d.Jobs[j][0], d.Jobs[j][1]
		for r := start; r < n && (best == nil || r+1 < len(best)); r++ {
			if load[r][0]+cpu > d.Capacity[0] || load[r][1]+mem > d.Capacity[1] {
				continue
			}
			slot[j] = r
			load[r][0] += cpu
			load[r][1] += mem
			search(i+1, max(end, r+1))
			load[r][0] -= cpu
			load[r][1] -= mem
		}
	}
	search(0, 0)
	return best
}

func main() {
	dec, enc := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var d deployment
		if dec.Decode(&d) != nil {
			return
		}
		if enc.Encode(plan(d)) != nil {
			return
		}
	}
}
