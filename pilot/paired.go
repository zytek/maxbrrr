package main

import (
	"fmt"
	"net/http"
	"net/http/httptest"
	"slices"
	"sync"
	"time"
)

// Two loopback fixtures, no inference. Stagger completion by 125 ms within
// each group. Only the chosen public reference is streamed as SSE.
func fakeEndpoint(fixtures []task) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var slot, index int
		if _, e := fmt.Sscanf(r.URL.Path, "/%d/%d", &slot, &index); e != nil || slot < 0 || slot >= 4 || index < 0 || index >= len(fixtures) {
			http.Error(w, "bad slot", 400)
			return
		}
		text := []rune(fixtures[index].Ref)
		w.Header().Set("Content-Type", "text/event-stream")
		for i := range 4 {
			time.Sleep(time.Duration(300+125*slot) * time.Millisecond / 4)
			finish := ""
			if i == 3 {
				finish = "stop"
			}
			data := map[string]any{"model": active.Model, "provider": "Featherless", "choices": []any{map[string]any{"index": 0, "delta": map[string]string{"content": string(text[len(text)*i/4 : len(text)*(i+1)/4])}, "finish_reason": finish}}}
			fmt.Fprintf(w, "data: %s\n\n", encode(data))
			w.(http.Flusher).Flush()
		}
		fmt.Fprint(w, "data: [DONE]\n\n")
	}))
}

type replaySlot struct {
	Fixture                       string
	Lane, Endpoint                int
	Dispatch, Service, Grade, End float64
	OK                            bool
}
type dualTrial struct {
	Cycle, Groups       int
	Joint, Spread, Wall float64
	Slots               []replaySlot
}

func dualWave(cycle, groups, firstEndpoint int, servers [2]*httptest.Server, fixtures []task) dualTrial {
	w := dualTrial{Cycle: cycle, Groups: groups, Slots: make([]replaySlot, 4*groups)}
	var wg, ready sync.WaitGroup
	ready.Add(len(w.Slots))
	barrier := make(chan struct{})
	var zero time.Time
	for i := range w.Slots {
		wg.Add(1)
		go func() {
			defer wg.Done()
			side := (firstEndpoint + i/4) % 2
			lane := (4*cycle + i) % 8
			s := replaySlot{Lane: lane, Endpoint: side}
			server := servers[side]
			index := fixtureIndex(cycle, i, len(fixtures))
			t := fixtures[index]
			s.Fixture = t.Name
			url := fmt.Sprintf("%s/%d/%d", server.URL, i%4, index)
			ready.Done()
			<-barrier
			begin := time.Now()
			s.Dispatch = begin.Sub(zero).Seconds()
			res, e := server.Client().Get(url)
			if e == nil {
				src, status := stream(res.Body, &attempt{}, begin)
				res.Body.Close()
				s.Service = time.Since(begin).Seconds()
				if res.StatusCode == http.StatusOK && status == "" && src == t.Ref {
					g := run(t, src, lane, "")
					s.Grade = g.Wall
					s.OK = g.Status == "pass"
				}
			}
			s.End = time.Since(zero).Seconds()
			w.Slots[i] = s
		}()
	}
	ready.Wait()
	zero = time.Now()
	close(barrier)
	wg.Wait()
	w.Wall = time.Since(zero).Seconds()
	first, last, earliestEnd := w.Wall, 0., w.Wall
	for _, s := range w.Slots {
		first = min(first, s.Dispatch)
		last = max(last, s.Dispatch)
		earliestEnd = min(earliestEnd, s.Dispatch+s.Service)
	}
	w.Joint = max(0, earliestEnd-last)
	w.Spread = last - first
	return w
}
func paired(workload string) bool {
	fixtures := laneFixtures(workload)
	servers := [2]*httptest.Server{fakeEndpoint(fixtures), fakeEndpoint(fixtures)}
	for _, s := range servers {
		defer s.Close()
		s.Client().Timeout = 5 * time.Second
	}
	good := true
	var solo, both, grades []float64
	var successes int
	minJoint, maxSpread := 1., 0.
	var groups, groupGrades, drains, soloByServer, pairByServer [2][]float64
	for i := range 10 {
		for j, n := range []int{1, 2, 2, 1} {
			w := dualWave(i, n, j%2, servers, fixtures)
			fmt.Println(string(encode(w)))
			if w.Joint <= 0 || w.Spread > .1 || slices.ContainsFunc(w.Slots, func(s replaySlot) bool { return !s.OK }) {
				good = false
			}
			minJoint = min(minJoint, w.Joint)
			maxSpread = max(maxSpread, w.Spread)
			for _, s := range w.Slots {
				grades = append(grades, s.Grade)
				if s.OK {
					successes++
				}
			}
			if n == 1 {
				solo = append(solo, w.Wall)
				soloByServer[j%2] = append(soloByServer[j%2], w.Wall)
			} else {
				both = append(both, w.Wall)
				var ends, byEndpoint [2]float64
				for _, s := range w.Slots {
					g := s.Lane / 4
					groups[g] = append(groups[g], s.End)
					groupGrades[g] = append(groupGrades[g], s.Grade)
					ends[g] = max(ends[g], s.End)
					byEndpoint[s.Endpoint] = max(byEndpoint[s.Endpoint], s.End)
				}
				for k := range 2 {
					drains[k] = append(drains[k], ends[k])
					pairByServer[k] = append(pairByServer[k], byEndpoint[k])
				}
			}
		}
	}
	x, y := median(groups[0]), median(groups[1])
	a, b := median(solo), median(both)
	skew := max(x, y)/min(x, y) - 1
	_, p95 := quantiles(grades)
	aggregate := func(xs [2][]float64) [2]float64 { return [2]float64{median(xs[0]), median(xs[1])} }
	grade, drain, alone, shared := aggregate(groupGrades), aggregate(drains), aggregate(soloByServer), aggregate(pairByServer)
	bias := func(x [2]float64) float64 { return max(x[0], x[1])/min(x[0], x[1]) - 1 }
	for k := range 2 {
		good = good && shared[k] <= 1.15*alone[k]
	}
	good = good && bias(grade) <= .1 && bias(drain) <= .1
	good = good && successes == 240 && skew <= .1 && b/a <= 1.15 && *p95 <= 2
	fmt.Println(string(encode(map[string]any{"workload": workload, "gradeGroups": grade, "gradeSkew": bias(grade), "drainGroups": drain, "drainSkew": bias(drain), "soloServers": alone, "pairedServers": shared, "parallelEfficiency": a / b, "passed": successes, "minJoint": minJoint, "maxSpread": maxSpread, "gradeP95": *p95, "solo": a, "paired": b, "groups": []float64{x, y}, "skew": skew, "slowdown": b/a - 1, "eligible": good})))
	return good
}
