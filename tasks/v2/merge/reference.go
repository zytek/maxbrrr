package main

import (
	"encoding/json"
	"os"
)

type row struct {
	Key   string
	Rev   int
	Value *string
}

func main() {
	d := json.NewDecoder(os.Stdin)
	e := json.NewEncoder(os.Stdout)
	for {
		var q struct{ Rows []row }
		if d.Decode(&q) != nil {
			return
		}
		revs := map[string]int{}
		out := map[string]string{}
		for _, r := range q.Rows {
			if v, ok := revs[r.Key]; ok && v > r.Rev {
				continue
			}
			revs[r.Key] = r.Rev
			if r.Value == nil {
				delete(out, r.Key)
			} else {
				out[r.Key] = *r.Value
			}
		}
		e.Encode(out)
	}
}
