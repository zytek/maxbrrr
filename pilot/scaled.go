package main

import "math/rand"

// Exhaustively score all windows on a small grid, then dilate by a fixed
// factor. Scores between grid points interpolate, so only adjacent maxima
// contribute extra ties. This oracle shares no event sweep with reference.go.
func scaled(n int) example {
	const ticks, width, scale = 100037, 17029, 9991
	rng := rand.New(rand.NewSource(20270101))
	delta := make([]int64, ticks+1)
	spans := make([][3]int, n)
	for i := range spans {
		a := rng.Intn(ticks)
		b := a + 1 + rng.Intn(ticks-a)
		v := rng.Intn(101) - 50
		delta[a] += int64(v)
		delta[b] -= int64(v)
		spans[i] = [3]int{a * scale, b * scale, v}
	}
	area := make([]int64, ticks+1)
	var level int64
	for i := range ticks {
		level += delta[i]
		area[i+1] = area[i] + level
	}
	best, prev := int64(-1<<62), int64(-1<<62)
	first, count := 0, 0
	for s := 0; s <= ticks-width; s++ {
		v := area[s+width] - area[s]
		if v > best {
			best = v
			first = s
			count = 0
		}
		if v == best {
			count++
			if prev == v {
				count += scale - 1
			}
		}
		prev = v
	}
	return example{"scaled", encode(map[string]any{"ticks": ticks * scale, "width": width * scale, "spans": spans}), encode(map[string]any{"score": best * scale, "first": first * scale, "count": count})}
}
func extended(t *task) {
	switch t.Name {
	case "algorithm":
		t.Cases = append(t.Cases, scaled(5000))
	case "delta":
		a := make([]int, 5000)
		for i := range a {
			a[i] = 5000 - i
		}
		t.Cases = append(t.Cases, example{"overflow", encode(map[string]any{"mod": 1000000, "samples": a}), encode(map[string]int64{"total": 4998995001, "wraps": 4999})})
	}
}
