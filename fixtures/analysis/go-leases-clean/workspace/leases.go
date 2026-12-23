package main

import (
	"fmt"
	"strings"
)

type Event struct {
	At, TTL int
	Key     string
}

// Admit lists keys of leases accepted by a fresh scheduler.
func Admit(events []Event) string {
	expiry := make(map[string]int)
	var accepted []string
	for _, event := range events {
		if until, seen := expiry[event.Key]; seen && event.At < until {
			continue
		}
		accepted = append(accepted, event.Key)
		expiry[event.Key] = event.At + event.TTL
	}
	return strings.Join(accepted, ",")
}

func main() {
	fmt.Println("renew=" + Admit([]Event{{0, 5, "a"}, {2, 9, "a"}, {5, 1, "a"}}))
	fmt.Println("race=" + Admit([]Event{{1, 1, "b"}, {1, 3, "c"}, {1, 2, "b"}}))
	fmt.Println("instant=" + Admit([]Event{{-4, 0, "a"}, {-4, 2, "a"}}))
	fmt.Println("vacant=" + Admit(nil))
}
