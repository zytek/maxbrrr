# Plan a deployment

Schedule jobs in the fewest rounds. Input has three arrays. `capacity` is [CPU, memory] available each round. Each entry of `jobs` is a [CPU, memory] demand for one whole round. Job IDs are zero-based indices. Each `edges` pair [a,b] requires job a to finish in a strictly earlier round than b.

Return an array of nonempty rounds in time order, each an array of integer job IDs. Use every job exactly once. Within a round, neither sum may exceed its capacity. Acceptable schedules include all optima in any within-round order. For no jobs return [].

There are 0 to 10 jobs. Both capacities are integers from 1 to 100. Each demand is an integer from 1 through its corresponding capacity. Edges are distinct, use valid IDs and form an acyclic graph.

For `{"capacity":[4,4],"jobs":[[2,2],[2,1],[1,2]],"edges":[[0,2]]}`, both `[[0,1],[2]]` and `[[0],[2,1]]` are optimal.
