from bisect import bisect_right


def next_batch(events, cursor, limit):
    """Report IDs after cursor, with a bookmark if more remain."""
    start = bisect_right(events, cursor)
    window = events[start : start + limit + 1]
    batch = window[:limit]
    bookmark = window[-1] if len(window) > limit else "-"
    ids = ",".join(map(str, batch))
    return f"{ids}|{bookmark}"


if __name__ == "__main__":
    probes = {
        "fresh": ([3, 5, 9], 0, 2),
        "retry": ([3, 5, 9], 3, 2),
        "gap": ([3, 5, 9, 20], 4, 1),
        "done": ([3, 5, 9], 9, 4),
    }
    for label, args in probes.items():
        print(f"{label}={next_batch(*args)}")
