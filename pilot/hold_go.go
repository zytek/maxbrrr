package main

import (
	"fmt"
	"math/rand"
	"strings"
)

// These are a separate audit set. They do not enter the original task ID.
func goHoldouts(name string) []example {
	const size = 32
	r := rand.New(rand.NewSource(20270102))
	out := make([]example, 0, size)
	for i := range size {
		var input, want any
		switch name {
		case "parser":
			input, want = holdCommand(r, i)
		case "delta":
			input, want = holdMeter(r, i)
		case "merge":
			input, want = holdReplica(r, i)
		case "algorithm":
			input, want = holdWindows(r, i)
		default:
			return nil
		}
		out = append(out, example{
			Name:  fmt.Sprintf("audit-%s-%02d", name, i),
			Input: encode(input),
			Want:  encode(want),
		})
	}
	// Only the primary set can contain the single-byte dangling escape.
	// Use different unterminated spans here to require an explicit zero.
	if name == "parser" {
		for i, line := range []string{"'猫\\", "\"a\\\""} {
			out = append(out, example{
				Name:  fmt.Sprintf("audit-parser-zero-%d", i),
				Input: encode(map[string]string{"line": line}),
				Want:  encode(map[string]any{"error": "quote", "at": 0}),
			})
		}
	}
	return out
}

// Render already-known words. Each atom is complete, so arbitrary
// concatenations remain valid, including immediately before an error.
func holdCommand(r *rand.Rand, i int) (any, any) {
	atoms := [][2]string{
		{"''", ""}, {`""`, ""}, {"🦊", "🦊"}, {"\r\n\x00", "\r\n\x00"},
		{`'a "\'`, `a "\`}, {`"b\"'"`, `b"'`}, {`\#`, "#"}, {`\\`, `\`},
		{"\\\t", "\t"}, {`\ `, " "}, {`\'`, "'"}, {`\🦆`, "🦆"},
		{"e\u0301", "e\u0301"}, {"'\t# '", "\t# "}, {"\u00a0", "\u00a0"},
	}
	var line strings.Builder
	line.WriteString(strings.Repeat("\t", i%3))
	words := []map[string]any{}
	for j := 0; j < 2+i%5; j++ {
		at, text := line.Len(), ""
		for k := 0; k < 1+(i+j)%4; k++ {
			atom := atoms[r.Intn(len(atoms))]
			line.WriteString(atom[0])
			text += atom[1]
		}
		if j%2 == 0 {
			line.WriteString("#")
			text += "#"
		}
		words = append(words, map[string]any{"at": at, "text": text})
		line.WriteString(" \t")
	}
	want := map[string]any{"words": words}
	switch i % 8 {
	case 0:
		line.WriteString("# broken ' \\")
	case 1, 2:
		line.WriteString("x猫")
		want = map[string]any{"error": "quote", "at": line.Len()}
		if i%8 == 1 {
			line.WriteString("'no end\\")
		} else {
			line.WriteString(`"no end\"`)
		}
	case 3, 4:
		if i%8 == 3 {
			line.WriteString(`"bad`)
		}
		want = map[string]any{"error": "escape", "at": line.Len()}
		line.WriteByte('\\')
	}
	return map[string]string{"line": line.String()}, want
}

// Within each uninterrupted run, distances telescope to the last reading
// minus the first plus one full modulus for each descent.
func holdMeter(r *rand.Rand, i int) (any, any) {
	mod := []int{2, 3, 11, 999983, 1000000}[i%5]
	n := 3 + i*2
	if i == 31 {
		n, mod = 5000, 1000000
	}
	samples := make([]any, n)
	for j := range samples {
		if i == 31 {
			samples[j] = mod - 1 - 2*j
		} else if r.Intn(4) != 0 {
			samples[j] = r.Intn(mod)
		}
	}
	var distance, wraps int64
	for j := 0; j < n; j++ {
		if samples[j] == nil {
			continue
		}
		first := samples[j].(int)
		for j+1 < n && samples[j+1] != nil {
			if samples[j].(int) > samples[j+1].(int) {
				wraps++
			}
			j++
		}
		distance += int64(samples[j].(int) - first)
	}
	return map[string]any{"mod": mod, "samples": samples},
		map[string]int64{"total": distance + int64(mod)*wraps, "wraps": wraps}
}

// A row survives exactly when it is live and no row dominates it.
func holdReplica(r *rand.Rand, i int) (any, any) {
	type row struct {
		Key   string `json:"key"`
		Rev   int    `json:"rev"`
		Value any    `json:"value"`
	}
	keys := []string{"a", "A", "Aa", "aa", "AA", "null", "Rev"}
	revs := []int{-1 << 31, -2, -1, 0, 1, 1<<31 - 1}
	values := []any{nil, nil, "", "null", "🪁", "\t ", "e\u0301", "\n\x00"}
	rows := make([]row, 7+i)
	for j := range rows {
		rows[j] = row{keys[r.Intn(len(keys))], revs[r.Intn(len(revs))], values[r.Intn(len(values))]}
	}
	if i%8 == 0 {
		rows = append(rows, row{"Z", -1 << 31, nil}, row{"Z", -1 << 31, ""})
	}
	want := map[string]string{}
outer:
	for j, a := range rows {
		if a.Value == nil {
			continue
		}
		for k, b := range rows {
			if a.Key == b.Key && (b.Rev > a.Rev || b.Rev == a.Rev && k > j) {
				continue outer
			}
		}
		want[a.Key] = a.Value.(string)
	}
	return map[string]any{"rows": rows}, want
}

// Recompute every tick from the original spans for each candidate window.
// Small grids make this independent brute-force oracle cheap.
func holdWindows(r *rand.Rand, i int) (any, any) {
	ticks := 6 + i
	width := 1 + r.Intn(ticks)
	if i%8 == 0 {
		width = ticks
	} else if i%8 == 1 {
		width = 1
	}
	spans := make([][3]int, 1+i%12)
	for j := range spans {
		a := r.Intn(ticks)
		spans[j] = [3]int{a, a + 1 + r.Intn(ticks-a), r.Intn(101) - 50}
	}
	if i%3 == 0 {
		spans = append(spans, spans[0])
	}
	if i%4 == 0 {
		spans = append(spans, [3]int{0, ticks, -50})
	}
	best, first, count := 0, 0, 0
	for s := 0; s <= ticks-width; s++ {
		score := 0
		for t := s; t < s+width; t++ {
			for _, span := range spans {
				if span[0] <= t && t < span[1] {
					score += span[2]
				}
			}
		}
		if s == 0 || score > best {
			best, first, count = score, s, 0
		}
		if score == best {
			count++
		}
	}
	return map[string]any{"ticks": ticks, "width": width, "spans": spans},
		map[string]int{"score": best, "first": first, "count": count}
}
