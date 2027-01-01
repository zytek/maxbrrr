//go:build ignore

package main

import (
	"cmp"
	"encoding/json"
	"os"
	"slices"
)

type change struct {
	Key   string
	Rev   int
	Value *string
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var q struct{ Rows []change }
		if in.Decode(&q) != nil {
			return
		}
		// Stable ordering keeps the last tied arrival at the end of each group.
		slices.SortStableFunc(q.Rows, func(a, b change) int {
			if a.Key != b.Key {
				return cmp.Compare(a.Key, b.Key)
			}
			return cmp.Compare(a.Rev, b.Rev)
		})
		live := map[string]string{}
		for i, r := range q.Rows {
			if i+1 < len(q.Rows) && r.Key == q.Rows[i+1].Key {
				continue
			}
			if r.Value != nil {
				live[r.Key] = *r.Value
			}
		}
		out.Encode(live)
	}
}
