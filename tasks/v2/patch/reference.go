func admit(limit, window int, requests []Request) []bool {
	out := make([]bool, len(requests))
	var used [100]int
	left := 0
	for i, r := range requests {
		for left < i && requests[left].At <= r.At-window {
			p := requests[left]
			if out[left] {
				used[p.Key] -= p.Cost
			}
			left++
		}
		if used[r.Key]+r.Cost <= limit {
			out[i] = true
			used[r.Key] += r.Cost
		}
	}
	return out
}
