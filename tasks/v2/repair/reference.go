package main

import (
	"encoding/json"
	"os"
)

type Chunk struct {
	At   int   `json:"at"`
	Data []int `json:"data"`
}

type Receipt struct {
	OK   bool `json:"ok"`
	Next int  `json:"next"`
}

func receive(n int, chunks []Chunk) ([]Receipt, []int) {
	buf := make([]int, n)
	for i := range buf {
		buf[i] = -1
	}
	receipts := []Receipt{}
	next := 0
	for _, c := range chunks {
		end := c.At + len(c.Data)
		ok := c.At >= 0 && end <= n
		if ok {
			for j, v := range c.Data {
				p := c.At + j
				if buf[p] >= 0 && buf[p] != v {
					ok = false
					break
				}
			}
		}
		if ok {
			copy(buf[c.At:], c.Data)
			for next < n && buf[next] >= 0 {
				next++
			}
		}
		receipts = append(receipts, Receipt{OK: ok, Next: next})
	}
	return receipts, buf
}

func main() {
	in := json.NewDecoder(os.Stdin)
	out := json.NewEncoder(os.Stdout)
	var req struct {
		Size   int
		Chunks []Chunk
	}
	for in.Decode(&req) == nil {
		receipts, buf := receive(req.Size, req.Chunks)
		if out.Encode(map[string]any{"receipts": receipts, "bytes": buf}) != nil {
			return
		}
	}
}
