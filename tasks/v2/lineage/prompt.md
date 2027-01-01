Report the transitive download footprint for each release. An edge (parent, child) means parent depends on child. The graph may contain self-loops, cycles, and shared dependencies. Foreign keys are valid. There are at most 16 packages, 32 edges and 4 releases and all totals fit in signed 53 bits.

Start from the release's root package and follow edges in their given direction. A blocked package cannot be entered or traversed, including at the root. Ignore a blocked path if there is another usable path to the same target. Other release roots are ordinary packages when traversing.

Return a row for every release, ordered by root id ascending. The four integer columns, in order, are

1. Root id
2. Number of distinct reachable packages excluding the root itself
3. Total bytes of these packages, counting each package id once even for equal sizes
4. Maximum of the shortest usable edge distances from the root to each of these packages

Use zero for all three metrics if the root is blocked or no other package is reachable. For example, with edges (1,2), (1,3), (2,3) and (3,1), no blocks, and sizes 100, 8 and 8 for packages 1, 2 and 3, the row for root 1 is [1,2,16,1]. Bound the recursion so cycles terminate.
