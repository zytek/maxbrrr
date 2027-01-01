# Repair a rolling quota

Replace only `admit` in this Go 1.26 module. Each call starts empty. Process requests in slice order, including ties. At time t, accept a request iff its cost plus the costs of previously **accepted** requests for the same key with times in (t-window, t] is at most limit. Return one boolean per request in order, with a non-nil empty slice for no requests.

Times are nondecreasing integers from 0 to 1,000,000. Keys are integers from 0 to 99. Limit, window and costs are integers from 1 to 1000. There are at most 1000 requests.

```go
type Request struct { At, Key, Cost int }

func admit(limit, window int, requests []Request) []bool {
    var out []bool
    for i, r := range requests {
        used := 0
        for _, p := range requests[:i] {
            if p.At >= r.At-window {
                used += p.Cost
            }
        }
        out = append(out, used+r.Cost < limit)
    }
    return out
}
```

Reproduction: `admit(3, 5, []Request{{0,1,3}, {1,1,2}, {5,1,3}})` returns [false,false,false]. Expect [true,false,true].

Return only the complete replacement function with the same signature and parameter names. No markdown, package, imports, other top-level declarations, directives or I/O. Use only Go built-ins, Request and your own local definitions. The host supplies the types and driver.
