package main

import (
	"fmt"
	"math/rand"
	"slices"
	"strings"
)

func stateHoldouts(name string) []example {
	switch name {
	case "envelope":
		return envelopeHoldouts()
	case "simulation":
		var out []example
		for i, ttl := range []int{1, 2, 3, 5, 7, 9, 15, 20, 32, 99, 300, 1000} {
			out = append(out, spoolHoldout(i, ttl))
		}
		return out
	}
	return nil
}

// Fixed AES-GCM known-answer examples from the public GCM specification
// (McGrew and Viega, cases 7, 13, 16). Store the fields separately so
// the expected wire order is independent of Go's cipher.AEAD representation.
func envelopeHoldouts() []example {
	type fields = map[string]string
	var out []example
	add := func(label string, in, want fields) {
		out = append(out, example{Name: "hold-" + label, Input: encode(in), Want: encode(want)})
	}
	const nonce = "cafebabefacedbaddecaf888"
	const key = "feffe9928665731c6d6a8f9467308308feffe9928665731c6d6a8f9467308308"
	const aad = "feedfacedeadbeeffeedfacedeadbeefabaddad2"
	const text = "d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b39"
	const tag = "76fc6ece0f4e1768cddf8853bb2d551b"
	const body = "522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c97598a2bd2555d1aa8cb08e48590dbb3da7b08b1056828838c5f61e6393ba7a0abcc9f662"
	const wire = nonce + tag + body
	z := strings.Repeat("0", 24)
	for _, v := range []struct{ label, k, n, a, p, w string }{
		{"256-aad", key, nonce, aad, text, wire},
		{"256-empty", strings.Repeat("0", 64), z, "", "", z + "530f8afbc74536b9a963b4f1c4cb738b"},
		{"192-empty", strings.Repeat("0", 48), z, "", "", z + "cd33b28ac773f74ba00ed1f312572435"},
	} {
		add(v.label+"-seal", fields{"op": "seal", "key": v.k, "nonce": strings.ToUpper(v.n), "aad": v.a, "data": strings.ToUpper(v.p)}, fields{"data": v.w})
		add(v.label+"-open", fields{"op": "open", "key": strings.ToUpper(v.k), "aad": v.a, "data": strings.ToUpper(v.w)}, fields{"data": v.p})
	}
	for _, v := range []struct{ label, k, a, w, code string }{
		{"odd-key", key + "0", aad, wire, "invalid"},
		{"short-key", key[2:], aad, wire, "invalid"},
		{"long-key", key + "00", aad, wire, "invalid"},
		{"odd-aad", key, aad + "0", wire, "invalid"},
		{"whitespace", key, aad, wire + "\n ", "invalid"},
		{"nonhex", key, aad, wire + "gf", "invalid"},
		{"empty-wire", key, aad, "", "invalid"},
		{"wrong-nonce", key, aad, "00" + wire[2:], "auth"},
		{"wrong-body", key, aad, wire[:len(wire)-2] + "00", "auth"},
		{"tag-last", key, aad, nonce + body + tag, "auth"},
		{"long-wire", key, aad, wire + strings.Repeat("aa", 33000), "auth"},
	} {
		add(v.label, fields{"op": "open", "key": v.k, "aad": v.a, "data": v.w}, fields{"error": v.code})
	}
	add("long-nonce", fields{"op": "seal", "key": key, "nonce": nonce + "ff", "data": text, "aad": aad}, fields{"error": "invalid"})
	return out
}

// Give each ready job and team a distinct arrival rank. Find the winning
// job by scanning all jobs. This deliberately uses neither the reference's
// nested FIFOs nor its cursor over lease history.
func spoolHoldout(seed, ttl int) example {
	rng := rand.New(rand.NewSource(20270101 + int64(seed)))
	type job struct {
		id, team string
		rank     int
	}
	type lease struct {
		job   *job
		until int
	}
	seen := map[string]bool{}
	ready := map[string]*job{}
	turn := map[string]int{}
	active := map[int]lease{}
	clock, issued, rank := 0, 0, 0
	queue := func(j *job) {
		rank++
		j.rank = rank
		ready[j.id] = j
		if turn[j.team] == 0 {
			turn[j.team] = rank
		}
	}
	type event = map[string]any
	var events []event
	var results []any
	step := func(e event) {
		e["at"] = clock
		events = append(events, e)
		var expired []int
		for t, l := range active {
			if l.until <= clock {
				expired = append(expired, t)
			}
		}
		slices.SortFunc(expired, func(a, b int) int {
			if d := active[a].until - active[b].until; d != 0 {
				return d
			}
			return a - b
		})
		for _, t := range expired {
			queue(active[t].job)
			delete(active, t)
		}
		var result any
		switch e["op"] {
		case "push":
			id := e["id"].(string)
			result = !seen[id]
			if !seen[id] {
				seen[id] = true
				queue(&job{id: id, team: e["team"].(string)})
			}
		case "take":
			var best *job
			for _, j := range ready {
				if best == nil || turn[j.team] < turn[best.team] || (best.team == j.team && j.rank < best.rank) {
					best = j
				}
			}
			if best != nil {
				delete(ready, best.id)
				delete(turn, best.team)
				for _, j := range ready {
					if j.team == best.team {
						rank++
						turn[best.team] = rank
						break
					}
				}
				issued++
				active[issued] = lease{best, clock + ttl}
				result = event{"id": best.id, "token": issued}
			}
		case "finish", "retry":
			t := e["token"].(int)
			l, ok := active[t]
			result = ok
			if ok {
				delete(active, t)
				if e["op"] == "retry" {
					queue(l.job)
				}
			}
		}
		results = append(results, result)
	}
	for i := range 12 {
		step(event{"op": "push", "id": fmt.Sprintf("job/%d", i), "team": fmt.Sprintf("group/%d", i%4)})
	}
	for range 9 {
		step(event{"op": "take"})
	}
	step(event{"op": "retry", "token": 3})
	step(event{"op": "finish", "token": 7})
	clock = ttl
	step(event{"op": "finish", "token": 1})
	for range 12 {
		step(event{"op": "take"})
	}
	target := 100 + seed*30
	if ttl == 1000 {
		target = 2000 // boundary event count and input larger than a default Scanner buffer
	}
	for len(events) < target {
		if rng.Intn(4) == 0 {
			clock += 1 + rng.Intn(ttl)
		}
		switch rng.Intn(10) {
		case 0, 1, 2:
			step(event{"op": "push", "id": fmt.Sprintf("item/%04d", rng.Intn(target/4)), "team": fmt.Sprintf("队/%d", rng.Intn(7))})
		case 3, 4, 5, 6:
			step(event{"op": "take"})
		default:
			token := issued - rng.Intn(8)
			if rng.Intn(3) == 0 {
				token = rng.Intn(20001) - 10000
			}
			step(event{"op": []string{"finish", "retry"}[rng.Intn(2)], "token": token})
		}
	}
	if clock > 1000000 {
		panic("simulation clock outside contract")
	}
	return example{Name: fmt.Sprintf("hold-ttl-%d", ttl), Input: encode(event{"ttl": ttl, "events": events}), Want: encode(results)}
}
