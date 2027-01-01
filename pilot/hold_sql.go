package main

import (
	"fmt"
	"math/rand/v2"
	"slices"
	"strings"
)

// These are independent post-run checks. Keep them out of load and the
// primary score. Change the name/version if changing any generated inputs.
func sqlHoldouts(name string) []example {
	var out []example
	for i := range 12 {
		rng := rand.New(rand.NewPCG(20270101, uint64(i)))
		switch name {
		case "ledger":
			out = append(out, ledgerHold(i, rng))
		case "lineage":
			out = append(out, lineageHold(i, rng))
		}
	}
	return out
}

func ledgerHold(seed int, rng *rand.Rand) example {
	var b strings.Builder
	n, sales, rates := 3+rng.IntN(10), 8+rng.IntN(30), 6+rng.IntN(30)
	switch seed {
	case 0:
		n, sales, rates = 20, 40, 40
	case 1:
		rates = 0
	case 2:
		sales = 0
	case 3:
		rates = 4 // Only the explicit priority and tie cases below.
	}
	// Index 0 is a real merchant with ID -1. Only a *negative index*
	// represents a global rate. Merchant IDs -1, 0, 1 also catch bad
	// sentinel handling and joins that use an ID as a truth value.
	rows := make([][4]int, n)
	for i := range rows {
		rows[i][0] = i - 1
		fmt.Fprintf(&b, "INSERT INTO merchants VALUES (%d);", i-1)
	}
	type rate struct {
		id, owner, start, end, fee int
		// In this generator only, end == start encodes no expiry.
	}
	offers := make([]rate, rates)
	ids := rng.Perm(rates)
	for j := range offers {
		start := rng.IntN(11) - 5
		r := rate{ids[j] - 3, rng.IntN(n), start, start + rng.IntN(6), rng.IntN(25) - 5}
		if j%3 == 0 {
			r.owner = -1
		}
		switch j {
		case 0:
			r = rate{r.id, -1, 0, 0, 5}
		case 1:
			r = rate{r.id, 0, -2, 1, 0}
		case 2, 3:
			r = rate{r.id, 1, -1, 2, 20 * j}
		}
		offers[j] = r
		owner, end := "NULL", "NULL"
		if r.owner >= 0 {
			owner = fmt.Sprint(r.owner - 1)
		}
		if r.end != r.start {
			end = fmt.Sprint(r.end)
		}
		fmt.Fprintf(&b, "INSERT INTO rates VALUES (%d,%s,%d,%s,%d);", r.id, owner, r.start, end, r.fee)
	}
	for i := range sales {
		merchant, tick, gross, void := rng.IntN(n), rng.IntN(15)-7, rng.IntN(100)-20, rng.IntN(5)/4
		if i < 6 {
			merchant, tick, void = i%2, i/2, 0
		}
		if i == 0 {
			gross = 1 << 35
		}
		fmt.Fprintf(&b, "INSERT INTO sales VALUES (%d,%d,%d,%d,%d);", i-2, merchant-1, tick, gross, void)
		if void != 0 {
			continue
		}
		row := &rows[merchant]
		row[1]++
		// Two lookups, specific first. Within each scope scan directly for
		// the most recent valid offer, breaking ties on the numeric ID.
		found := false
		for _, owner := range []int{merchant, -1} {
			var best rate
			for _, r := range offers {
				if r.owner != owner || tick < r.start || (r.end != r.start && tick >= r.end) {
					continue
				}
				if !found || r.start > best.start || (r.start == best.start && r.id > best.id) {
					best, found = r, true
				}
			}
			if found {
				row[3] += gross - best.fee
				break
			}
		}
		if !found {
			row[2]++
		}
	}
	return example{Name: fmt.Sprintf("hold-ledger-v1-%02d", seed), Input: encode(b.String()), Want: encode(rows)}
}

func lineageHold(seed int, rng *rand.Rand) example {
	var b strings.Builder
	n := 7 + rng.IntN(10)
	if seed == 0 || seed == 1 {
		n = 16
	}
	// Scramble labels independently of edge direction and include IDs
	// that overlap in decimal form (e.g. 1 and 11).
	ids := []int{-1, 0, 1, 11, -11, 10, 2, 12, 21, -2, 3, 30, 13, 31, 23, 32}[:n]
	rng.Shuffle(n, func(i, j int) { ids[i], ids[j] = ids[j], ids[i] })
	size, blocked := make([]int, n), make([]int, n)
	for i := range n {
		size[i] = rng.IntN(5)
		if i == n-1 {
			size[i] = 1 << 35
		}
		if seed >= 2 && (i == 1 || i > 4 && rng.IntN(5) == 0) {
			blocked[i] = 1
		}
		fmt.Fprintf(&b, "INSERT INTO packages VALUES (%d,%d,%d);", ids[i], size[i], blocked[i])
	}
	edges := make([][]int, n)
	add := func(i, j int) {
		edges[i] = append(edges[i], j)
		fmt.Fprintf(&b, "INSERT INTO dependencies VALUES (%d,%d);", ids[i], ids[j])
	}
	switch seed {
	case 0:
		for i := range n { // Maximal graph with two ways around the ring.
			add(i, (i+1)%n)
			add(i, (i+n-1)%n)
		}
	case 1:
		for i := range n - 1 { // Longest possible shortest path.
			add(i, i+1)
		}
	default:
		// A blocked shortcut 0->1->4 and usable bypass 0->2->3->4.
		add(0, 1)
		add(1, 4)
		add(0, 2)
		add(2, 3)
		add(3, 4)
		add(4, 0)
		add(3, 3)
		for _, k := range rng.Perm(n * n)[:rng.IntN(26)] {
			i, j := k/n, k%n
			if !slices.Contains(edges[i], j) {
				add(i, j)
			}
		}
	}
	rows := make([][4]int, 0, 4)
	for _, root := range []int{0, 1, 3, n - 1} {
		fmt.Fprintf(&b, "INSERT INTO releases VALUES (%d);", ids[root])
		row := [4]int{ids[root]}
		// BFS discovers each reachable ID at its shortest distance.
		if blocked[root] == 0 {
			dist := map[int]int{root: 0}
			queue := []int{root}
			for head := 0; head < len(queue); head++ {
				i := queue[head]
				for _, j := range edges[i] {
					if _, seen := dist[j]; seen || blocked[j] != 0 {
						continue
					}
					dist[j] = dist[i] + 1
					queue = append(queue, j)
					row[1]++
					row[2] += size[j]
					row[3] = max(row[3], dist[j])
				}
			}
		}
		rows = append(rows, row)
	}
	slices.SortFunc(rows, func(a, b [4]int) int { return a[0] - b[0] })
	return example{Name: fmt.Sprintf("hold-lineage-v1-%02d", seed), Input: encode(b.String()), Want: encode(rows)}
}
