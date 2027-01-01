//go:build ignore

package main

import (
	"encoding/json"
	"os"
	"slices"
)

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var q struct {
			Size   int
			Chunks []struct {
				At   int
				Data []int
			}
		}
		if in.Decode(&q) != nil {
			return
		}
		buf := make([]int, q.Size)
		for i := range buf {
			buf[i] = -1
		}
		log := []map[string]any{}
		for _, chunk := range q.Chunks {
			staged := slices.Clone(buf)
			ok := chunk.At >= 0 && chunk.At+len(chunk.Data) <= q.Size
			if ok {
				for i, b := range chunk.Data {
					k := chunk.At + i
					if staged[k] != -1 && staged[k] != b {
						ok = false
						break
					}
					staged[k] = b
				}
			}
			if ok {
				buf = staged
			}
			next := slices.Index(buf, -1)
			if next < 0 {
				next = q.Size
			}
			log = append(log, map[string]any{"next": next, "ok": ok})
		}
		out.Encode(map[string]any{"receipts": log, "bytes": buf})
	}
}
