//go:build ignore

package main

import (
	"encoding/json"
	"os"
	"slices"
)

type request struct {
	TTL    int
	Events []struct {
		At, Token    int
		Op, ID, Team string
	}
}

type job struct{ id, team string }
type lease struct {
	job
	expires int
}

func spool(q request) []any {
	seen := map[string]bool{}
	active := map[int]lease{}
	issued := 0
	// Store jobs in a single arrival list. The team rotation determines
	// which team's first occurrence to remove on a take.
	var waiting []job
	var rotation []string
	add := func(j job) {
		if !slices.Contains(rotation, j.team) {
			rotation = append(rotation, j.team)
		}
		waiting = append(waiting, j)
	}

	results := make([]any, len(q.Events))
	for i, e := range q.Events {
		var expired []int
		for token, l := range active {
			if l.expires <= e.At {
				expired = append(expired, token)
			}
		}
		slices.SortFunc(expired, func(a, b int) int {
			if diff := active[a].expires - active[b].expires; diff != 0 {
				return diff
			}
			return a - b
		})
		for _, token := range expired {
			add(active[token].job)
			delete(active, token)
		}
		switch e.Op {
		case "push":
			results[i] = !seen[e.ID]
			if !seen[e.ID] {
				seen[e.ID] = true
				add(job{e.ID, e.Team})
			}
		case "take":
			if len(rotation) == 0 {
				continue
			}
			team := rotation[0]
			rotation = rotation[1:]
			matches := func(j job) bool { return j.team == team }
			k := slices.IndexFunc(waiting, matches)
			j := waiting[k]
			waiting = slices.Delete(waiting, k, k+1)
			if slices.ContainsFunc(waiting, matches) {
				rotation = append(rotation, team)
			}
			issued++
			active[issued] = lease{j, e.At + q.TTL}
			results[i] = map[string]any{"token": issued, "id": j.id}
		case "retry", "finish":
			l, ok := active[e.Token]
			results[i] = ok
			delete(active, e.Token)
			if ok && e.Op == "retry" {
				add(l.job)
			}
		}
	}
	return results
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var q request
		if in.Decode(&q) != nil {
			return
		}
		out.Encode(spool(q))
	}
}
