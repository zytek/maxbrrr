# Find the busiest fixed-length window

A measurement covers integer ticks 0 through T−1. Input is
`{"ticks":T,"width":W,"spans":[[a,b,v],...]}`. Each span adds its signed
weight v to every tick t with a ≤ t < b. Add overlapping and duplicate spans
independently. Uncovered ticks have load zero. Spans can arrive in any order.

For every **integer** start s from 0 through T−W inclusive, the score is
the sum of the loads at ticks s through s+W−1. Return
`{"score":M,"first":F,"count":C}` where M is the highest score, F is
the earliest start attaining M and C counts all starts attaining M,
including starts inside plateaus and in disjoint ties. A window is required
even when every score is negative.

Examples, one input followed by its output

```json
{"ticks":6,"width":2,"spans":[[1,4,3],[3,6,-1]]}
{"score":6,"first":1,"count":1}
{"ticks":5,"width":3,"spans":[[2,3,7]]}
{"score":7,"first":0,"count":3}
{"ticks":7,"width":2,"spans":[]}
{"score":0,"first":0,"count":6}
```

All inputs are valid integers with 1 ≤ W ≤ T ≤ 1,000,000,000,
0 ≤ a < b ≤ T and −50 ≤ v ≤ 50. There are 0 to 100,000 spans per
record. Each JSON input line fits in 4 MiB. Use exact integer arithmetic.
Time and memory should depend on the number of spans, with no iteration
over the full tick range or all possible starts.
