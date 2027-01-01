package main

import (
	"fmt"
	"sync"
	"time"
)

func loadTest() bool {
	good := true
	// ABBA, alternate physical group for the solo and simultaneous comparisons.
	for _, name := range []string{"simulation", "ledger", "algorithm"} {
		t := load(name)
		for block := 0; block < 4; block++ {
			for _, count := range []int{4, 8, 8, 4} {
				start := time.Now()
				var wg sync.WaitGroup
				results := make([]grade, count)
				for i := range count {
					wg.Add(1)
					go func(i int) { defer wg.Done(); results[i] = run(t, t.Ref, (4*block+i)%8, "") }(i)
				}
				wg.Wait()
				fmt.Println(string(encode([]any{block, count, time.Since(start).Seconds(), results, name})))
				for _, g := range results {
					good = good && g.Status == "pass"
				}
			}
		}
	}
	return good
}
