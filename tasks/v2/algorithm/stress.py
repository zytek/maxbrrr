"""Produce a deterministic cases.json array with an independent dense oracle.

Run offline inside isolation with Python 3.11+. Size controls span count.
Scale time by an integer to cover large horizons while retaining exact ties.
"""

import argparse
import json
from itertools import accumulate, pairwise
from random import Random


def case(n: int, seed: int) -> dict:
    rng = Random(seed)
    ticks = 100_037
    width = 17_029
    scale = 9_991
    delta = [0] * (ticks + 1)
    spans = []
    for _ in range(n):
        a = rng.randrange(ticks)
        b = rng.randrange(a + 1, ticks + 1)
        weight = rng.randint(-50, 50)
        delta[a] += weight
        delta[b] -= weight
        spans.append([scale * a, scale * b, weight])
    # Prefix of cumulative loads, before dilation. Check every possible start.
    area = list(accumulate(accumulate(delta[:-1]), initial=0))
    scores = [area[s + width] - area[s] for s in range(ticks - width + 1)]
    peak = max(scores)
    # After dilation the scores interpolate linearly between adjacent samples.
    # Each adjacent pair at the peak adds scale-1 extra optimal starts.
    ties = sum(a == b == peak for a, b in pairwise(scores))
    return {
        "name": f"scaled-{n}-{seed}",
        "input": {"ticks": ticks * scale, "width": width * scale, "spans": spans},
        "want": {
            "score": peak * scale,
            "first": scores.index(peak) * scale,
            "count": scores.count(peak) + ties * (scale - 1),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=80_000)
    parser.add_argument("--seed", type=int, default=20270101)
    args = parser.parse_args()
    if not 0 <= args.size <= 100_000:
        parser.error("size must be in [0, 100000]")
    print(json.dumps([case(args.size, args.seed)], separators=(",", ":")))
