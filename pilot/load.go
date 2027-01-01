package main

import (
	"fmt"
	"math"
	"slices"
	"sync"
	"time"
)

type wave struct {
	Task          string
	Cycle, Width  int
	Wall, Overlap float64
	Grades        []grade
	Fixtures      []string
}
type gate struct {
	Task                                          string
	Waves, Attempts, Passed                       int
	Solo, Paired, Slowdown, Skew, P95, MinOverlap float64
	Groups                                        [2]float64
	Eligible                                      bool
}

func median(x []float64) float64 {
	slices.Sort(x)
	n := len(x)
	return (x[n/2] + x[(n-1)/2]) / 2
}
func qualify(waves []wave) gate {
	q := gate{Task: waves[0].Task, Waves: len(waves), MinOverlap: math.MaxFloat64}
	var solo, paired, wall []float64
	var groups [2][]float64
	for _, w := range waves {
		if w.Width == 4 {
			solo = append(solo, w.Wall)
		} else {
			paired = append(paired, w.Wall)
		}
		q.MinOverlap = min(q.MinOverlap, w.Overlap)
		for _, g := range w.Grades {
			q.Attempts++
			if g.Status == "pass" {
				q.Passed++
			}
			wall = append(wall, g.Wall)
			if w.Width == 8 {
				groups[g.Lane/4] = append(groups[g.Lane/4], g.Wall)
			}
		}
	}
	q.Solo = median(solo)
	q.Paired = median(paired)
	q.Slowdown = q.Paired/q.Solo - 1
	a, b := median(groups[0]), median(groups[1])
	q.Groups = [2]float64{a, b}
	q.Skew = max(a, b)/min(a, b) - 1
	slices.Sort(wall)
	q.P95 = wall[int(math.Ceil(float64(len(wall))*.95))-1]
	q.Eligible = q.Passed == 240 && q.Attempts == 240 && q.Waves == 40 && q.MinOverlap > 0 && q.Slowdown <= .15 && q.Skew <= .10 && q.P95 <= 2
	return q
}

// Both groups see the same slot assignments. Each four-lane group has
// two Go submissions and two SQL queries, with rotating finish order.
func laneFixtures(name string) []task {
	names := []string{name}
	switch name {
	case "repair-packing-sql":
		names = []string{"repair", "packing", "ledger", "lineage"}
	case "parser-simulation-sql":
		names = []string{"parser", "simulation", "ledger", "lineage"}
	}
	out := make([]task, len(names))
	for i, n := range names {
		out[i] = load(n)
	}
	return out
}
func fixtureIndex(cycle, slot, size int) int { return (slot + cycle) % size }
func measureWave(name string, fixtures []task, cycle, width int) wave {
	w := wave{Task: name, Cycle: cycle, Width: width, Grades: make([]grade, width), Fixtures: make([]string, width)}
	var wg, ready sync.WaitGroup
	ready.Add(width)
	barrier := make(chan struct{})
	for i := range width {
		wg.Add(1)
		go func() {
			defer wg.Done()
			ready.Done()
			<-barrier
			t := fixtures[fixtureIndex(cycle, i, len(fixtures))]
			w.Fixtures[i] = t.Name
			w.Grades[i] = run(t, t.Ref, (4*cycle+i)%8, "")
		}()
	}
	ready.Wait()
	start := time.Now()
	close(barrier)
	wg.Wait()
	w.Wall = time.Since(start).Seconds()
	// All guest timestamps originate in the same VM monotonic clock.
	latest, earliest := 0., math.MaxFloat64
	for _, g := range w.Grades {
		latest = max(latest, g.GuestStart)
		earliest = min(earliest, g.GuestStart+g.Guest)
	}
	w.Overlap = max(0, earliest-latest)
	return w
}
func loadTest(names ...string) bool {
	good := true
	for _, name := range names {
		fixtures := laneFixtures(name)
		var waves []wave
		for cycle := range 10 {
			for _, width := range []int{4, 8, 8, 4} {
				w := measureWave(name, fixtures, cycle, width)
				waves = append(waves, w)
				fmt.Println(string(encode(w)))
			}
		}
		g := qualify(waves)
		fmt.Println(string(encode(g)))
		good = good && g.Eligible
	}
	return good
}
