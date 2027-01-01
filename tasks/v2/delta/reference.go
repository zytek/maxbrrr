package main

import (
	"encoding/json"
	"os"
)

func main() {
	d := json.NewDecoder(os.Stdin)
	e := json.NewEncoder(os.Stdout)
	for {
		var q struct {
			Mod     int
			Samples []*int
		}
		if d.Decode(&q) != nil {
			return
		}
		n, w, p := 0, 0, -1
		for _, v := range q.Samples {
			if v == nil {
				p = -1
				continue
			}
			if p >= 0 {
				n += *v - p
				if *v < p {
					w++
					n += q.Mod
				}
			}
			p = *v
		}
		e.Encode(map[string]int{"total": n, "wraps": w})
	}
}
