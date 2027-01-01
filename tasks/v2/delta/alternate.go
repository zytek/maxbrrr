//go:build ignore

package main

import (
	"encoding/json"
	"os"
)

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var q struct {
			Mod     int64
			Samples []*int64
		}
		if in.Decode(&q) != nil {
			return
		}
		var total, wraps int64
		for i := 1; i < len(q.Samples); i++ {
			a, b := q.Samples[i-1], q.Samples[i]
			if a == nil || b == nil {
				continue
			}
			d := *b - *a
			total += (d + q.Mod) % q.Mod
			if d < 0 {
				wraps++
			}
		}
		out.Encode(map[string]int64{"total": total, "wraps": wraps})
	}
}
