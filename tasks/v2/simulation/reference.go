package main

import (
	"encoding/json"
	"os"
)

type event struct {
	At, Token    int
	Op, ID, Team string
}

type replay struct {
	TTL    int
	Events []event
}

type lease struct {
	id       string
	deadline int
	active   bool
}

func run(r replay) []any {
	owner := map[string]string{}
	jobs := map[string][]string{}
	var teams []string
	enqueue := func(id string) {
		team := owner[id]
		if len(jobs[team]) == 0 {
			teams = append(teams, team)
		}
		jobs[team] = append(jobs[team], id)
	}

	// All leases have the same TTL, so token order is also expiry order.
	leases := []lease{{}}
	next := 1
	out := make([]any, 0, len(r.Events))
	for _, e := range r.Events {
		for next < len(leases) && leases[next].deadline <= e.At {
			if leases[next].active {
				enqueue(leases[next].id)
				leases[next].active = false
			}
			next++
		}
		var answer any
		switch e.Op {
		case "push":
			_, seen := owner[e.ID]
			if !seen {
				owner[e.ID] = e.Team
				enqueue(e.ID)
			}
			answer = !seen
		case "take":
			if len(teams) == 0 {
				break
			}
			team := teams[0]
			teams = teams[1:]
			id := jobs[team][0]
			jobs[team] = jobs[team][1:]
			if len(jobs[team]) > 0 {
				teams = append(teams, team)
			}
			answer = map[string]any{"id": id, "token": len(leases)}
			leases = append(leases, lease{id, e.At + r.TTL, true})
		case "finish", "retry":
			t := e.Token
			valid := t > 0 && t < len(leases) && leases[t].active
			if valid {
				leases[t].active = false
				if e.Op == "retry" {
					enqueue(leases[t].id)
				}
			}
			answer = valid
		}
		out = append(out, answer)
	}
	return out
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var r replay
		if in.Decode(&r) != nil {
			return
		}
		if err := out.Encode(run(r)); err != nil {
			panic(err)
		}
	}
}
